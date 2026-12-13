"""Train only on human WikiQA labels. Keep text and per-query rankings local."""

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean

import torch
from burrow.branches import WIKI_FEATURES, BranchRanker
from burrow.ranking import REVISION, Ranker
from train_branches import DATA, SEED, examples, metrics, train, webb_examples
from wikiqa import SHA256, load


def encode(encoder, model, case):
    return model.inputs(
        encoder,
        case["question"],
        case["concept"],
        case["context"],
        [(r["title"], r["text"]) for r in case["candidates"]],
    )


def training_data(encoder, model, cases):
    # Concatenate variable-length groups without padding the normalization statistics.
    inputs, comparisons = [], []
    offset = 0
    for case in cases:
        rows = encode(encoder, model, case)
        inputs.append(rows)
        for good in case["useful"]:
            for bad in range(len(rows)):
                if bad not in case["useful"]:
                    comparisons.append((0, offset + good, offset + bad))
        offset += len(rows)
    return torch.cat(inputs).unsqueeze(0), torch.tensor(comparisons).T


def evaluate(encoder, model, old, cases):
    results = []
    for case in cases:
        order = model.compare(encode(encoder, model, case))
        order["previous"] = old.compare(encode(encoder, old, case))["burrow"]
        results.append({**case, "order": order})
    summary = {}
    for method in results[0]["order"]:
        rows = [metrics(c["order"][method], c["useful"]) for c in results]
        summary[method] = {key: round(mean(r[key] for r in rows), 6) for key in rows[0]}
    return {"summary": summary, "cases": results}


def paired_interval(cases):
    """Percentile interval for top-1 differences, resampling whole articles."""
    groups = defaultdict(list)
    for case in cases:
        order = case["order"]
        hits = [int(order[m][0] in case["useful"]) for m in ("burrow", "minilm")]
        groups[case["concept"]].append(hits[0] - hits[1])
    rng = random.Random(SEED)
    articles = [(sum(group), len(group)) for group in groups.values()]
    draws = []
    for _ in range(10000):
        sample = rng.choices(articles, k=len(articles))
        draws.append(sum(s for s, _ in sample) / sum(n for _, n in sample))
    draws.sort()
    return [round(draws[i], 6) for i in (250, 9749)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", type=Path, default=Path(".burrow/models/wikiqa.pt"))
    parser.add_argument("--report", type=Path, default=Path("apps/web/src/wikiqa-results.json"))
    parser.add_argument("--cases", type=Path, default=Path(".burrow/data/wikiqa-test.json"))
    args = parser.parse_args()
    torch.set_num_threads(2)
    torch.manual_seed(SEED)
    torch.use_deterministic_algorithms(True)
    data, stats = load()
    encoder = Ranker(".burrow/models/minilm")
    old = BranchRanker.load(Path(".burrow/models/branch-ranker.pt"))
    if old.schema == WIKI_FEATURES:
        raise ValueError("The reference checkpoint must use the original synthetic model")
    # Initialize the training network from the seed independently of the reference model.
    template = BranchRanker(WIKI_FEATURES)
    print("Encoding", stats, flush=True)
    train_x, pairs = training_data(encoder, template, data["train"])
    valid_x, valid_pairs = training_data(encoder, template, data["validation"])
    torch.manual_seed(SEED)
    weights, epoch, history = train(train_x, pairs, valid_x, valid_pairs, WIKI_FEATURES)
    print("Selected epoch", epoch, "of", len(history), "pairs", pairs.shape[1], flush=True)
    temporary = args.checkpoint.with_suffix(".tmp")
    torch.save(
        {"state": weights, "encoder": REVISION, "features": WIKI_FEATURES, "dataset": SHA256}, temporary
    )
    model = BranchRanker.load(temporary)
    held_out = evaluate(encoder, model, old, data["test"])
    report = {
        "training": {
            "dataset": SHA256,
            "splits": stats,
            "pairs": pairs.shape[1],
            "epoch": epoch,
            "loss": history,
            "seed": SEED,
            "parameters": sum(p.numel() for p in model.parameters()),
            "encoder": REVISION,
            "torch": torch.__version__,
        },
        "wikiqa": {
            "summary": held_out["summary"],
            "top1_delta_minilm_ci95": paired_interval(held_out["cases"]),
        },
        "test": evaluate(encoder, model, old, examples(json.loads(DATA.read_text()))["test"]),
        "webb": evaluate(encoder, model, old, webb_examples()),
    }
    for key in ("wikiqa", "test", "webb"):
        print(key, report[key]["summary"])
    args.cases.write_text(json.dumps(held_out["cases"], ensure_ascii=False))
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(args.checkpoint)


if __name__ == "__main__":
    main()

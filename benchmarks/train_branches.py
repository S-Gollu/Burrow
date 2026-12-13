"""Train the branch ranker on CPU and export the comparisons shown in Burrow."""

import argparse
import hashlib
import json
import math
from collections import Counter
from copy import deepcopy
from pathlib import Path
from statistics import mean

import torch
from burrow.branches import FEATURES, BranchRanker, features
from burrow.catalog import field_graph
from burrow.ranking import REVISION, Ranker
from torch.nn import functional as F

DATA = Path("benchmarks/branches.json")
SEED = 31415


def examples(topics):
    splits = {"train": [], "validation": [], "test": []}
    seen_topics = set()
    seen_questions = set()
    passage_splits = {}
    for topic in topics:
        group = topic["concept"]
        if group in seen_topics:
            raise ValueError(f"Duplicate topic: {group}")
        seen_topics.add(group)
        candidates = topic["candidates"]
        titles = [item["title"] for item in candidates]
        if len(set(titles)) != 6 or len(titles) != 6:
            raise ValueError(f"Expected six distinct branches for {group}")
        split = topic["split"]
        for item in candidates:
            if passage_splits.setdefault(item["text"], split) != split:
                raise ValueError("Candidate passage crosses splits")
        for case in topic["questions"]:
            question = case["question"]
            if question in seen_questions or len(case["useful"]) != 2 or len(set(case["useful"])) != 2:
                raise ValueError(f"Invalid question or labels: {question}")
            seen_questions.add(question)
            splits[split].append(
                {
                    "question": question,
                    "concept": group,
                    "context": topic["context"],
                    "candidates": candidates,
                    "useful": [titles.index(label) for label in case["useful"]],
                }
            )
    return splits


def webb_examples():
    graph = field_graph()
    candidates = []
    for node in graph.nodes:
        p = graph.sources[node.citations[0]]
        candidates.append({"title": p.title, "text": p.quote, "url": p.url, "label": node.label})
    indices = {node.id: i for i, node in enumerate(graph.nodes)}
    return [
        {
            "question": case["question"],
            "concept": graph.nodes[0].label,
            "context": graph.nodes[0].explanation,
            "candidates": candidates,
            "useful": [indices[case["concept"]]],
        }
        for case in json.loads(Path("benchmarks/workloads.json").read_text())
    ]


def encode(encoder, cases):
    return torch.stack(
        [
            features(
                encoder,
                case["question"],
                case["concept"],
                case["context"],
                [(c["title"], c["text"]) for c in case["candidates"]],
            )
            for case in cases
        ]
    )


def pairs(cases):
    # Compare every useful candidate with every distractor for the same question.
    return torch.tensor(
        [
            (i, good, bad)
            for i, case in enumerate(cases)
            for good in case["useful"]
            for bad in range(len(case["candidates"]))
            if bad not in case["useful"]
        ]
    ).T


def loss(scores, comparisons):
    query, good, bad = comparisons
    return F.softplus(scores[query, bad] - scores[query, good]).mean()


def train(train_x, train_pairs, valid_x, valid_pairs, schema=FEATURES):
    model = BranchRanker(schema)
    rows = train_x.reshape(-1, len(schema))
    model.mean.copy_(rows.mean(0))
    model.scale.copy_(rows.std(0).clamp_min(1e-6))
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.01, weight_decay=0.01)
    best_loss = math.inf
    best_epoch = 0
    history = []
    for epoch in range(1, 201):
        optimizer.zero_grad()
        loss(model(train_x), train_pairs).backward()
        optimizer.step()
        with torch.no_grad():
            training = loss(model(train_x), train_pairs).item()
            validation = loss(model(valid_x), valid_pairs).item()
        history.append([round(training, 6), round(validation, 6)])
        if validation < best_loss:
            best_loss = validation
            best_epoch = epoch
            best = deepcopy(model.state_dict())
        if epoch - best_epoch >= 20:
            break
    if not best_epoch:
        raise ValueError("No finite validation loss")
    return best, best_epoch, history


def metrics(order, useful):
    hits = [int(i in useful) for i in order[:3]]
    discounts = [1 / math.log2(i + 2) for i in range(len(hits))]
    return {
        "top1": hits[0],
        "recall": sum(hits) / len(useful),
        "ndcg": sum(a * b for a, b in zip(hits, discounts, strict=True))
        / sum(discounts[: len(useful)]),
    }


def evaluate(model, encoder, cases):
    rankings = model.compare(encode(encoder, cases))
    summary = {}
    for name, orders in rankings.items():
        rows = [metrics(order, case["useful"]) for order, case in zip(orders, cases, strict=True)]
        summary[name] = {key: round(mean(row[key] for row in rows), 6) for key in rows[0]}
    return {
        "summary": summary,
        "cases": [
            {**case, "order": {name: orders[i] for name, orders in rankings.items()}}
            for i, case in enumerate(cases)
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-path", default=".burrow/models/minilm")
    parser.add_argument("--checkpoint", type=Path, default=Path(".burrow/models/branch-ranker.pt"))
    parser.add_argument("--report", type=Path, default=Path("apps/web/src/branch-results.json"))
    args = parser.parse_args()
    torch.manual_seed(SEED)
    torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    topics = json.loads(DATA.read_text())
    splits = examples(topics)
    encoder = Ranker(args.model_path)
    train_pairs = pairs(splits["train"])
    weights, epoch, history = train(
        encode(encoder, splits["train"]),
        train_pairs,
        encode(encoder, splits["validation"]),
        pairs(splits["validation"]),
    )
    args.checkpoint.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.checkpoint.with_suffix(".tmp")
    torch.save({"state": weights, "encoder": REVISION, "features": FEATURES}, temporary)
    model = BranchRanker.load(temporary)
    report = {
        "training": {
            "topics": Counter(t["split"] for t in topics),
            "questions": {name: len(rows) for name, rows in splits.items()},
            "pairs": train_pairs.shape[1],
            "parameters": sum(p.numel() for p in model.parameters()),
            "seed": SEED,
            "torch": torch.__version__,
            "encoder": REVISION,
            "dataset": hashlib.sha256(DATA.read_bytes()).hexdigest(),
            "epoch": epoch,
            "loss": history,
        },
        "test": evaluate(model, encoder, splits["test"]),
        "webb": evaluate(model, encoder, webb_examples()),
    }
    temporary.replace(args.checkpoint)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(f"Selected epoch {epoch} of {len(history)}")
    for split in ("test", "webb"):
        print(split, report[split]["summary"])


if __name__ == "__main__":
    main()

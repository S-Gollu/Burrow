"""Measure passage ranking against one human-labelled relevant passage per question."""

import argparse
import json
import platform
import statistics
import time
from datetime import UTC, datetime
from pathlib import Path

from burrow.catalog import field_graph
from burrow.ranking import MODEL, REVISION, Ranker


def evaluate(path):
    catalog = field_graph()
    passages = list(catalog.sources.values())
    keys = {n.id: n.citations[0] for n in catalog.nodes}
    cases = json.loads(Path("benchmarks/workloads.json").read_text())
    results = []
    for name, ranker in (
        [("lexical", Ranker()), ("minilm", Ranker(path))] if path else [("lexical", Ranker())]
    ):
        rows = []
        for case in cases:
            start = time.perf_counter()
            ordered = sorted(
                passages,
                key=lambda p: ranker.score(case["question"], p.title + " " + p.quote),
                reverse=True,
            )
            rank = next(i for i, p in enumerate(ordered, 1) if p.id == keys[case["concept"]])
            rows.append(
                {
                    "question": case["question"],
                    "expected": case["concept"],
                    "rank": rank,
                    "latency_seconds": round(time.perf_counter() - start, 5),
                }
            )
        results.append(
            {
                "ranker": name,
                "recall_at_3": statistics.mean(r["rank"] <= 3 for r in rows),
                "mrr": statistics.mean(1 / r["rank"] for r in rows),
                "cases": rows,
            }
        )
    return {
        "date": datetime.now(UTC).isoformat(),
        "platform": platform.platform(),
        "cpu": platform.machine(),
        "python": platform.python_version(),
        "model": MODEL if path else None,
        "revision": REVISION if path else None,
        "passages": len(passages),
        "results": results,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--model-path", default="")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(evaluate(args.model_path), indent=2) + "\n")

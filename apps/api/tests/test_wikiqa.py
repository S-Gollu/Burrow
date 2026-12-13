import json
from pathlib import Path

import pytest
from wikiqa import SHA256, prepare


def group(key, question, sentence, labels="01"):
    return [
        {
            "DocumentID": key,
            "DocumentTitle": f"Article {key}",
            "QuestionID": key,
            "Question": question,
            "Sentence": f"{sentence} {i}",
            "Label": label,
        }
        for i, label in enumerate(labels)
    ]


def test_wikiqa_protects_held_out_groups():
    reserved = set()
    test, skipped = prepare({"a": group("a", "What?", "One")}, reserved)
    assert skipped == 0 and test[0]["useful"] == [1]
    train, skipped = prepare(
        {
            "a": group("a", "Which?", "Two"),
            "b": group("b", "what", "Three"),
            "c": group("c", "Where?", "ONE"),
            "d": group("d", "When?", "Four", "00"),
            "e": group("e", "How?", "Five", "11"),
            "f": group("f", "Why?", "Six", "101"),
        },
        reserved,
    )
    assert skipped == 3
    assert len(train) == 1 and train[0]["useful"] == [0, 2]


def test_wikiqa_report_contains_aggregate_results_only():
    root = Path(__file__).resolve().parents[3]
    report = json.loads((root / "apps/web/src/wikiqa-results.json").read_text())
    assert report["training"]["dataset"] == SHA256
    assert "cases" not in report["wikiqa"]
    assert sum(s["raw_rows"] for s in report["training"]["splits"].values()) == 29258
    prior = json.loads((root / "apps/web/src/branch-results.json").read_text())
    for split in ("test", "webb"):
        assert report[split]["summary"]["previous"] == prior[split]["summary"]["burrow"]


def test_short_lists_and_variable_groups():
    pytest.importorskip("torch")
    from train_branches import metrics
    from train_wikiqa import training_data

    assert metrics([1, 0], [1]) == {"top1": 1, "recall": 1, "ndcg": 1}
    cases, _ = prepare({"a": group("a", "Why?", "One"), "b": group("b", "How?", "Two", "101")}, set())

    class Stub:
        def inputs(self, encoder, question, concept, context, candidates):
            import torch

            return torch.zeros(len(candidates), 8)

    matrix, pairs = training_data(None, Stub(), cases)
    assert matrix.shape == (1, 5, 8)
    assert pairs.T.tolist() == [[0, 1, 0], [0, 2, 3], [0, 4, 3]]

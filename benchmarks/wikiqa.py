"""Read Microsoft's pinned WikiQA release locally, without executing bundled code."""

import csv
import hashlib
import io
import zipfile
from collections import defaultdict
from pathlib import Path

from burrow.models import normalized

ARCHIVE = Path(".burrow/data/WikiQACorpus.zip")
SHA256 = "467c13f9e104552c0a9c16f41836ca8d89f9c0cc4b6e4355e104d5c3109ffa45"


def prepare(groups, reserved):
    cases = []
    keys = set()
    skipped = 0
    for rows in groups.values():
        row = rows[0]
        if {r["Label"] for r in rows} != {"0", "1"}:
            continue
        # Retain complete queries. Higher priority splits own shared articles and sentences.
        identifiers = {
            ("document", row["DocumentID"]),
            ("title", normalized(row["DocumentTitle"])),
            ("question", normalized(row["Question"])),
            *(("passage", normalized(r["Sentence"])) for r in rows),
        }
        if identifiers & reserved:
            skipped += 1
            continue
        keys.update(identifiers)
        title = row["DocumentTitle"]
        # WikiQA has a single article per query and no separate parent excerpt.
        cases.append(
            {
                "id": row["QuestionID"],
                "question": row["Question"],
                "concept": title,
                "context": title,
                "candidates": [
                    {
                        "title": title,
                        "text": r["Sentence"],
                        "label": r["Sentence"][:82].rstrip() + ("…" if len(r["Sentence"]) > 82 else ""),
                    }
                    for r in rows
                ],
                "useful": [i for i, r in enumerate(rows) if r["Label"] == "1"],
            }
        )
    reserved.update(keys)
    return cases, skipped


def load():
    if not ARCHIVE.exists() or hashlib.sha256(ARCHIVE.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Missing or unexpected WikiQA release. See BENCHMARKS.md.")
    data, stats, reserved = {}, {}, set()
    with zipfile.ZipFile(ARCHIVE) as archive:
        for split, name in (("test", "test"), ("validation", "dev"), ("train", "train")):
            groups = defaultdict(list)
            with archive.open(f"WikiQACorpus/WikiQA-{name}.tsv") as raw:
                for row in csv.DictReader(
                    io.TextIOWrapper(raw, encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE
                ):
                    groups[row["QuestionID"]].append(row)
            cases, skipped = prepare(groups, reserved)
            data[split] = cases
            stats[split] = {
                "raw_questions": len(groups),
                "raw_rows": sum(map(len, groups.values())),
                "overlaps": skipped,
                "questions": len(cases),
                "rows": sum(len(c["candidates"]) for c in cases),
                "positive": sum(len(c["useful"]) for c in cases),
            }
    return data, stats

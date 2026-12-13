"""Local pairwise branch ranking on top of frozen MiniLM embeddings."""

import math
import re
from pathlib import Path

import torch
from torch import nn

from .models import normalized
from .ranking import REVISION, Ranker

FEATURES = (
    "question_passage_cosine",
    "question_title_cosine",
    "question_body_cosine",
    "concept_passage_cosine",
    "context_passage_cosine",
    "question_passage_overlap",
    "question_title_overlap",
    "context_passage_overlap",
)
LEXICAL = Ranker()
WIKI_FEATURES = (
    "question_passage_cosine",
    "question_body_cosine",
    "concept_body_cosine",
    "question_passage_overlap",
    "question_body_overlap",
    "content_coverage",
    "log_word_count",
    "numeric_answer",
)
STOP = {
    "a",
    "an",
    "the",
    "of",
    "in",
    "on",
    "at",
    "to",
    "and",
    "or",
    "is",
    "are",
    "were",
    "was",
    "be",
    "what",
    "how",
    "who",
    "where",
    "why",
    "when",
    "do",
    "does",
    "did",
}


def passage_features(encoder, question, concept, candidates):
    if not encoder.path:
        raise ValueError("Branch ranking requires local MiniLM weights")
    query = normalized(question)
    terms = set(query.split()) - STOP
    numeric = re.search(r"\b(when|year|date|how (many|much|long|old|far|tall|high))\b", query)
    rows = []
    for title, text in candidates:
        passage = f"{title} {text}"
        words = normalized(text).split()
        rows.append(
            [
                encoder.score(question, passage),
                encoder.score(question, text),
                encoder.score(concept, text),
                LEXICAL.score(question, passage),
                LEXICAL.score(question, text),
                len(terms.intersection(words)) / max(1, len(terms)),
                math.log1p(len(words)),
                float(bool(numeric and re.search(r"\d", text))),
            ]
        )
    return torch.tensor(rows, dtype=torch.float32)


def features(
    encoder: Ranker, question: str, concept: str, context: str, candidates: list[tuple[str, str]]
) -> torch.Tensor:
    if not encoder.path:
        raise ValueError("Branch ranking requires local MiniLM weights")
    rows = []
    for title, text in candidates:
        passage = f"{title} {text}"
        rows.append(
            [
                encoder.score(question, passage),
                encoder.score(question, title),
                encoder.score(question, text),
                encoder.score(concept, passage),
                encoder.score(context, passage),
                LEXICAL.score(question, passage),
                LEXICAL.score(question, title),
                LEXICAL.score(context, passage),
            ]
        )
    return torch.tensor(rows, dtype=torch.float32)


class BranchRanker(nn.Module):
    def __init__(self, schema=FEATURES):
        super().__init__()
        self.schema = schema
        self.register_buffer("mean", torch.zeros(len(schema)))
        self.register_buffer("scale", torch.ones(len(schema)))
        self.scorer = nn.Sequential(nn.Linear(len(schema), 16), nn.Tanh(), nn.Linear(16, 1, bias=False))

    @property
    def uses_wikiqa(self):
        return self.schema == WIKI_FEATURES

    def inputs(self, encoder, question, concept, context, candidates):
        if self.uses_wikiqa:
            return passage_features(encoder, question, concept, candidates)
        return features(encoder, question, concept, context, candidates)

    def forward(self, inputs):
        return self.scorer((inputs - self.mean) / self.scale).squeeze(-1)

    @torch.inference_mode()
    def compare(self, inputs):
        scores = {
            "burrow": self(inputs),
            "minilm": inputs[..., self.schema.index("question_passage_cosine")],
            "keyword": inputs[..., self.schema.index("question_passage_overlap")],
        }
        return {
            name: values.argsort(descending=True, stable=True).tolist()
            for name, values in scores.items()
        }

    @classmethod
    def load(cls, path: Path):
        data = torch.load(path, weights_only=True, map_location="cpu")
        if data["features"] not in (FEATURES, WIKI_FEATURES) or data["encoder"] != REVISION:
            raise ValueError("Incompatible branch ranker. Retrain with the current encoder.")
        model = cls(data["features"])
        model.load_state_dict(data["state"])
        return model.eval()

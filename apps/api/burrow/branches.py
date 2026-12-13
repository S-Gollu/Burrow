"""Local pairwise branch ranking on top of frozen MiniLM embeddings."""

from pathlib import Path

import torch
from torch import nn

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
    def __init__(self):
        super().__init__()
        self.register_buffer("mean", torch.zeros(len(FEATURES)))
        self.register_buffer("scale", torch.ones(len(FEATURES)))
        self.scorer = nn.Sequential(
            nn.Linear(len(FEATURES), 16), nn.Tanh(), nn.Linear(16, 1, bias=False)
        )

    def forward(self, inputs):
        return self.scorer((inputs - self.mean) / self.scale).squeeze(-1)

    @torch.inference_mode()
    def compare(self, inputs):
        scores = {
            "burrow": self(inputs),
            "minilm": inputs[..., FEATURES.index("question_passage_cosine")],
            "keyword": inputs[..., FEATURES.index("question_passage_overlap")],
        }
        return {
            name: values.argsort(descending=True, stable=True).tolist()
            for name, values in scores.items()
        }

    @classmethod
    def load(cls, path: Path):
        data = torch.load(path, weights_only=True, map_location="cpu")
        if data["features"] != FEATURES or data["encoder"] != REVISION:
            raise ValueError("Incompatible branch ranker. Retrain with the current encoder.")
        model = cls()
        model.load_state_dict(data["state"])
        return model.eval()

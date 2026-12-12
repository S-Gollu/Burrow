from functools import lru_cache
from threading import Lock

from .models import Passage, normalized

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
DIMENSION = 384


class Ranker:
    def __init__(self, model_path: str = ""):
        self.path = model_path
        self.lock = Lock()
        self.model = None

        self.vector = lru_cache(maxsize=2048)(self._encode)

    def _encode(self, text: str) -> tuple[float, ...]:
        import torch
        from transformers import AutoModel, AutoTokenizer

        with self.lock, torch.inference_mode():
            if self.model is None:
                torch.set_num_threads(2)
                self.tokenizer = AutoTokenizer.from_pretrained(self.path, local_files_only=True)
                self.model = AutoModel.from_pretrained(self.path, local_files_only=True).eval()
            inputs = self.tokenizer(text, return_tensors="pt", truncation=True, max_length=256)
            hidden = self.model(**inputs).last_hidden_state
            mask = inputs["attention_mask"].unsqueeze(-1)
            pooled = (hidden * mask).sum(1) / mask.sum(1).clamp(min=1)
            result = torch.nn.functional.normalize(pooled)[0].tolist()
            if len(result) != DIMENSION:
                raise ValueError("Incompatible embedding dimensions")
            return tuple(result)

    def score(self, a: str, b: str) -> float:
        if self.path:
            return sum(x * y for x, y in zip(self.vector(a), self.vector(b), strict=True))
        left, right = set(normalized(a).split()), set(normalized(b).split())
        return len(left & right) / max(1, len(left | right))

    def rank(self, question: str, passages: list[Passage]) -> list[Passage]:
        unique = {}
        for p in passages:
            unique.setdefault(p.url, p)
        return sorted(
            unique.values(),
            key=lambda p: self.score(question, p.title + " " + p.quote),
            reverse=True,
        )

from __future__ import annotations

import hashlib
import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator


def short_id(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:20]


def normalized(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


class Passage(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    url: str
    quote: str = Field(min_length=1, max_length=2400)
    publisher: str = Field(min_length=1, max_length=200)

    @field_validator("url")
    @classmethod
    def web_url(cls, url: str) -> str:
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
            raise ValueError("Expected a public HTTPS source URL")
        return url

    @property
    def id(self) -> str:
        return short_id(self.url + "\n" + self.quote)


class Concept(BaseModel):
    id: str
    label: str = Field(max_length=120)
    explanation: str = Field(max_length=2400)
    citations: list[str] = Field(min_length=1, max_length=8)
    category: str = Field(max_length=40)
    depth: int = Field(ge=0, le=3)
    expanded: bool = False
    method: str = "Research note"


class Edge(BaseModel):
    source: str
    target: str
    relation: str = Field(min_length=1, max_length=80)


class Graph(BaseModel):
    title: str
    mode: Literal["Field collection", "Wikipedia", "Exa"]
    nodes: list[Concept] = Field(min_length=1, max_length=40)
    edges: list[Edge]
    sources: dict[str, Passage]

    @model_validator(mode="after")
    def references_exist(self):
        ids = {n.id for n in self.nodes}
        if len(ids) != len(self.nodes) or any(k != p.id for k, p in self.sources.items()):
            raise ValueError("Invalid concept or passage identity")
        if any(c not in self.sources for n in self.nodes for c in n.citations):
            raise ValueError("Citation does not resolve")
        if any(e.source not in ids or e.target not in ids or e.target == e.source for e in self.edges):
            raise ValueError("Invalid relationship")
        return self


class Session(BaseModel):
    id: str
    created: str
    updated: str
    revision: int = 1
    graph: Graph
    share_key: str | None = None


class ResearchInput(BaseModel):
    topic: str = Field(min_length=2, max_length=240)
    request_id: str = Field(pattern=r"^[a-zA-Z0-9-]{12,64}$")

    @field_validator("topic")
    @classmethod
    def clean(cls, text: str) -> str:
        clean = " ".join(text.split())
        if len(clean) < 2:
            raise ValueError("Enter at least two characters")
        return clean

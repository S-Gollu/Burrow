import json
from pathlib import Path

from .models import Concept, Edge, Graph, Passage

DATA = json.loads((Path(__file__).parent / "data/webb.json").read_text())
BASE = "https://science.nasa.gov/mission/webb/"


def field_graph() -> Graph:
    nodes, edges, sources = [], [], {}
    for key, label, category, detail, path, title, quote, parent, relation in DATA["entries"]:
        passage = Passage(
            title=title,
            url=path if path.startswith("https://") else BASE + path,
            quote=quote,
            publisher="NASA",
        )
        sources[passage.id] = passage
        depth = next((n.depth + 1 for n in nodes if n.id == parent), 0)
        nodes.append(
            Concept(
                id=key,
                label=label,
                explanation=detail,
                category=category,
                method="Curated note",
                citations=[passage.id],
                depth=depth,
            )
        )
        if parent:
            edges.append(Edge(source=parent, target=key, relation=relation))
    # The overview describes multiple subsystems. Keep their supporting passages with it.
    nodes[0].citations += [n.citations[0] for n in nodes[1:5]]
    return Graph(
        title=DATA["title"], mode="Field collection", nodes=nodes, edges=edges, sources=sources
    )


def subset(graph: Graph, ids: set[str]) -> Graph:
    nodes = [n.model_copy() for n in graph.nodes if n.id in ids]
    citations = {c for n in nodes for c in n.citations}
    return Graph(
        title=graph.title,
        mode=graph.mode,
        nodes=nodes,
        sources={i: p for i, p in graph.sources.items() if i in citations},
        edges=[e for e in graph.edges if e.source in ids and e.target in ids],
    )


def example() -> Graph:
    graph = field_graph()
    return subset(graph, {n.id for n in graph.nodes[:6]})

import asyncio
import re
from collections.abc import Callable
from pathlib import Path

from . import metrics
from .catalog import example, field_graph, subset
from .models import Concept, Edge, Graph, normalized, short_id
from .providers import ResearchError, extractive, infer, retrieve
from .ranking import Ranker


class Pipeline:
    def __init__(self, config, store, client):
        self.config, self.store, self.client = config, store, client
        self.ranker = Ranker(config.model_path)
        self.branch_model = None
        if config.branch_model:
            from .branches import BranchRanker

            self.branch_model = BranchRanker.load(Path(config.branch_model))

    def compare_branches(self, question, concept, context, candidates):
        inputs = self.branch_model.inputs(self.ranker, question, concept, context, candidates)
        return self.branch_model.compare(inputs)

    async def run(
        self, owner, topic, emit: Callable, graph: Graph | None = None, parent_id: str | None = None
    ):
        emit("progress", {"stage": "Finding sources"})
        if graph is None and normalized(topic) in {
            "the webb observatory",
            "james webb space telescope",
            "webb",
            "jwst",
        }:
            return example()
        if graph and graph.mode == "Field collection":
            catalog = field_graph()
            ids = {n.id for n in graph.nodes}
            if parent_id == "webb":
                ids.update(n.id for n in catalog.nodes)
            else:
                ids.update(e.target for e in catalog.edges if e.source == parent_id)
            result = subset(catalog, ids)
            expanded = {n.id for n in graph.nodes if n.expanded} | {parent_id}
            for n in result.nodes:
                n.expanded = n.id in expanded
            emit("progress", {"stage": "Checking source passages"})
            return result

        parent = next((n for n in graph.nodes if n.id == parent_id), None) if graph else None
        query = parent.label if parent else topic
        # Prefer a short topic for encyclopedia search. Keep the full question for ranking.
        query = (
            re.sub(
                r"^(?:what (?:is|are)|how (?:does|do)|tell me about|explain)\s+",
                "",
                query,
                flags=re.IGNORECASE,
            ).strip(" ?")
            or topic
        )
        key = short_id(self.config.source + "|" + normalized(query))
        passages = await asyncio.to_thread(self.store.cached, owner, key) if self.store else None
        metrics.CACHE.labels("hit" if passages else "miss").inc()
        if not passages:
            passages = await retrieve(self.client, self.config, query)
            if self.store:
                await asyncio.to_thread(self.store.cache, owner, key, passages)
        emit("progress", {"stage": "Ranking evidence", "count": len(passages)})
        rank_expansion = parent is not None and self.branch_model is not None
        if rank_expansion:
            emit("progress", {"stage": "Ranking next branches"})
            context = graph.sources[parent.citations[0]].quote
            order = await asyncio.to_thread(
                self.compare_branches,
                topic,
                parent.label,
                context,
                [(p.title, p.quote) for p in passages],
            )
            ranked = [passages[i] for i in order["burrow"]]
        elif self.ranker.path and hasattr(self.store, "semantic_rank"):
            ranked = await asyncio.to_thread(
                self.store.semantic_rank, owner, query, passages, self.ranker
            )
        else:
            ranked = await asyncio.to_thread(self.ranker.rank, query, passages)
        emit("progress", {"stage": "Linking concepts"})
        if rank_expansion:
            # Preserve the learned ordering and exact source text even in an LLM workspace.
            findings = extractive(ranked)
        else:
            try:
                findings = await infer(
                    self.client, self.config, topic if not parent else parent.label, ranked
                )
            except ResearchError:
                emit("progress", {"stage": "Model unavailable. Using source excerpts"})
                findings = extractive(ranked)
        if not findings:
            raise ResearchError("No supported concepts were found.")
        documents = {p.id: p for p in ranked}
        nodes = [n.model_copy() for n in graph.nodes] if graph else []
        edges = list(graph.edges) if graph else []
        sources = dict(graph.sources) if graph else {}
        anchor = parent_id
        additions = 0
        for f in findings:
            source = documents[f.passage_id].model_copy(update={"quote": f.evidence})
            existing = next((n for n in nodes if normalized(n.label) == normalized(f.label)), None)
            if self.ranker.path and not existing:
                existing = await asyncio.to_thread(self._similar, nodes, f.label)
            if existing:
                node = existing
            else:
                depth = parent.depth + 1 if parent else (1 if nodes else 0)
                if len(nodes) >= 40:
                    break
                node = Concept(
                    id=short_id(normalized(f.label)),
                    label=f.label,
                    explanation=f.explanation,
                    citations=[source.id],
                    category="Concept" if nodes else "Research topic",
                    depth=depth,
                    method="Branch ranker · Source excerpt" if rank_expansion else f.method,
                )
                nodes.append(node)
                additions += 1
                sources[source.id] = source
            if anchor is None:
                anchor = node.id
            elif anchor != node.id and not any(
                e.source == anchor and e.target == node.id for e in edges
            ):
                edges.append(Edge(source=anchor, target=node.id, relation=f.relation))
            if nodes:
                preview = Graph(
                    title=graph.title if graph else topic,
                    mode="Exa" if self.config.source == "exa" else "Wikipedia",
                    nodes=nodes,
                    edges=edges,
                    sources=sources,
                )
                emit("graph", {"graph": preview.model_dump()})
            if rank_expansion and additions >= 3:
                break
        if parent:
            next(n for n in nodes if n.id == parent.id).expanded = True
        return Graph(
            title=graph.title if graph else topic,
            mode="Exa" if self.config.source == "exa" else "Wikipedia",
            nodes=nodes,
            edges=edges,
            sources=sources,
        )

    def _similar(self, nodes, label):
        return next((n for n in nodes if self.ranker.score(n.label, label) >= 0.94), None)

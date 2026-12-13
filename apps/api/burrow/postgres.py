from contextlib import contextmanager
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .models import Concept, Edge, Graph, Passage, Session, short_id
from .ranking import REVISION
from .store import Conflict, Limit, now


class PostgresStore:
    def __init__(self, dsn):
        self.dsn = dsn

    @contextmanager
    def transaction(self, owner, share="", snapshot=False):
        with psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=5) as db:
            if snapshot:
                db.execute("set transaction isolation level repeatable read, read only")
            db.execute("set local role burrow_api")
            db.execute("set local search_path to burrow, extensions")
            db.execute(
                "select set_config('burrow.owner',%s,true),set_config('burrow.share',%s,true)",
                (str(UUID(owner)), share),
            )
            yield db

    def _load(self, owner, sid, share=""):
        with self.transaction(owner, share, snapshot=True) as db:
            row = (
                db.execute("select * from sessions where id=%s", (sid,)).fetchone()
                if not share
                else db.execute(
                    "select * from sessions where id=%s and share_key=%s", (sid, share)
                ).fetchone()
            )
            if not row:
                raise KeyError(sid)
            sources = {
                r["id"]: Passage.model_validate(r)
                for r in db.execute("select * from sources where session_id=%s", (sid,))
            }
            citations = {}
            for c in db.execute("select * from citations where session_id=%s order by ordinal", (sid,)):
                citations.setdefault(c["node_id"], []).append(c["passage_id"])
            nodes = [
                Concept.model_validate({**n, "citations": citations[n["id"]]})
                for n in db.execute("select * from nodes where session_id=%s order by ordinal", (sid,))
            ]
            edges = [
                Edge.model_validate(e)
                for e in db.execute(
                    "select * from edges where session_id=%s order by source,target", (sid,)
                )
            ]
            return Session(
                id=str(row["id"]),
                created=row["created"].isoformat(),
                updated=row["updated"].isoformat(),
                revision=row["revision"],
                share_key=None if share else row["share_key"],
                graph=Graph(
                    title=row["title"], mode=row["mode"], nodes=nodes, edges=edges, sources=sources
                ),
            )

    def get(self, owner, sid):
        return self._load(owner, sid)

    def shared(self, sid, token):
        return self._load(str(UUID(int=0)), sid, token)

    def save(self, owner, session, expected):
        s = session.model_copy(update={"revision": expected + 1, "updated": now()})
        g = s.graph
        with self.transaction(owner) as db:
            db.execute("insert into profiles(id) values(%s) on conflict do nothing", (owner,))
            if expected:
                result = db.execute(
                    "update sessions set title=%s,mode=%s,updated=%s,revision=%s,share_key=%s where id=%s and owner=%s and revision=%s",
                    (g.title, g.mode, s.updated, s.revision, s.share_key, s.id, owner, expected),
                )
            else:
                result = db.execute(
                    "insert into sessions values(%s,%s,%s,%s,%s,%s,%s,%s) on conflict do nothing",
                    (s.id, owner, g.title, g.mode, s.created, s.updated, s.revision, s.share_key),
                )
            if result.rowcount != 1:
                raise Conflict()
            db.execute("delete from nodes where session_id=%s", (s.id,))
            db.execute("delete from sources where session_id=%s", (s.id,))
            with db.cursor() as cur:
                cur.executemany(
                    "insert into sources values(%s,%s,%s,%s,%s,%s)",
                    [(s.id, i, p.title, p.url, p.quote, p.publisher) for i, p in g.sources.items()],
                )
                cur.executemany(
                    "insert into nodes values(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    [
                        (
                            s.id,
                            n.id,
                            i,
                            n.label,
                            n.explanation,
                            n.category,
                            n.depth,
                            n.expanded,
                            n.method,
                        )
                        for i, n in enumerate(g.nodes)
                    ],
                )
                cur.executemany(
                    "insert into citations values(%s,%s,%s,%s)",
                    [(s.id, n.id, c, i) for n in g.nodes for i, c in enumerate(n.citations)],
                )
                cur.executemany(
                    "insert into edges values(%s,%s,%s,%s)",
                    [(s.id, e.source, e.target, e.relation) for e in g.edges],
                )
        return s

    def history(self, owner):
        with self.transaction(owner) as db:
            return list(
                db.execute(
                    "select s.id,s.title,s.updated,count(n.id) as count from sessions s join nodes n on s.id=n.session_id where owner=%s group by s.id order by updated desc limit 100",
                    (owner,),
                )
            )

    def reserve(self, owner, cap=40):
        with self.transaction(owner) as db:
            for bucket, limit in [("global", 200), (owner, cap)]:
                row = db.execute(
                    "insert into usage(bucket,operations) values(%s,1) on conflict(bucket,day) do update set operations=usage.operations+1 where usage.operations<%s returning operations",
                    (bucket, limit),
                ).fetchone()
                if not row:
                    raise Limit()

    def cached(self, owner, key):
        with self.transaction(owner) as db:
            row = db.execute(
                "select passages from research_cache where owner=%s and key=%s and expires>now()",
                (owner, key),
            ).fetchone()
            return [Passage.model_validate(p) for p in row["passages"]] if row else None

    def cache(self, owner, key, passages):
        with self.transaction(owner) as db:
            db.execute(
                "insert into research_cache values(%s,%s,now()+interval '1 day',%s) on conflict(owner,key) do update set expires=excluded.expires,passages=excluded.passages",
                (owner, key, Jsonb([p.model_dump() for p in passages])),
            )

    def semantic_rank(self, owner, question, passages, ranker):
        with self.transaction(owner) as db:
            lookup = {short_id(p.title + " " + p.quote): p for p in passages}
            existing = {
                r["digest"]
                for r in db.execute(
                    "select digest from embeddings where owner=%s and model=%s and digest=any(%s)",
                    (owner, REVISION, list(lookup)),
                )
            }
            for key in lookup.keys() - existing:
                p = lookup[key]
                vector = list(ranker.vector(p.title + " " + p.quote))
                db.execute(
                    "insert into embeddings values(%s,%s,%s,%s::vector) on conflict do nothing",
                    (owner, REVISION, key, str(vector)),
                )
            rows = db.execute(
                "select digest from embeddings where owner=%s and model=%s and digest=any(%s) order by embedding <=> %s::vector",
                (owner, REVISION, list(lookup), str(list(ranker.vector(question)))),
            )
            return [lookup[r["digest"]] for r in rows]

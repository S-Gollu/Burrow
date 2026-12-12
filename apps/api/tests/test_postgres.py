"""Run against an isolated PostgreSQL with pgvector. No remote credentials used."""

from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from burrow.catalog import example
from burrow.models import Session
from burrow.postgres import PostgresStore
from burrow.store import Conflict, now


def test_migration_isolation_sharing_and_vector_search(tmp_path):
    pgserver = pytest.importorskip("pgserver")
    server = pgserver.get_server(tmp_path / "pg")
    try:
        dsn = server.get_uri()
        a, b = str(uuid4()), str(uuid4())
        with psycopg.connect(dsn) as db:
            db.execute(
                "create schema auth; create schema extensions; create table auth.users(id uuid primary key)"
            )
            for user in (a, b):
                db.execute("insert into auth.users values(%s)", (user,))
            for p in sorted(Path("supabase/migrations").glob("*.sql")):
                db.execute(p.read_text())
        store = PostgresStore(dsn)
        g = example()
        s = store.save(a, Session(id=str(uuid4()), graph=g, created=now(), updated=now()), 0)
        assert store.get(a, s.id).graph.nodes == g.nodes and not store.history(b)
        with pytest.raises(KeyError):
            store.get(b, s.id)
        with pytest.raises(Conflict):
            store.save(b, s, 1)
        with store.transaction(b) as db:
            for table in ["nodes", "citations", "edges", "sources", "profiles"]:
                assert db.execute("select count(*) as n from " + table).fetchone()["n"] == 0
        s.share_key = "test-capability"
        s = store.save(a, s, 1)
        assert store.shared(s.id, s.share_key).graph.sources == g.sources
        s.share_key = None
        store.save(a, s, 2)
        with pytest.raises(KeyError):
            store.shared(s.id, "test-capability")
        passages = list(g.sources.values())
        store.reserve(a)
        store.cache(a, "demo", passages)
        assert store.cached(a, "demo") == passages and store.cached(b, "demo") is None

        class TestVectors:
            def vector(self, text):
                return (
                    [1.0, 0.0] + [0.0] * 382 if "mirror" in text.lower() else [0.0, 1.0] + [0.0] * 382
                )

        ranked = store.semantic_rank(a, "mirror", passages, TestVectors())
        assert "mirror" in ranked[0].title.lower()
    finally:
        server.cleanup()

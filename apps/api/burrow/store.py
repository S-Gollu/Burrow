"""Single-process, atomic file storage for the loopback development server."""

import json
import os
import secrets
import time
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock

from .models import Passage, Session, short_id


class Conflict(Exception):
    pass


class Limit(Exception):
    pass


def now() -> str:
    return datetime.now(UTC).isoformat()


class FileStore:
    def __init__(self, root: Path):
        self.root = root
        self.lock = RLock()

    def _path(self, category, key):
        return self.root / category / (short_id(key) + ".json")

    def _read(self, category, key):
        try:
            return json.loads(self._path(category, key).read_text())
        except FileNotFoundError:
            return None

    def _write(self, category, key, data):
        path = self._path(category, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(f.name, path)

    def get(self, owner, sid):
        row = self._read("sessions", sid)
        if not row or row["owner"] != owner:
            raise KeyError(sid)
        return Session.model_validate(row["session"])

    def shared(self, sid, token):
        row = self._read("sessions", sid)
        session = Session.model_validate(row["session"]) if row else None
        if not session or not session.share_key or not secrets.compare_digest(token, session.share_key):
            raise KeyError(sid)
        return session.model_copy(update={"share_key": None})

    def save(self, owner, session, expected):
        with self.lock:
            old = self._read("sessions", session.id)
            if (old and old["owner"] != owner) or (
                old["session"]["revision"] if old else 0
            ) != expected:
                raise Conflict()
            session = session.model_copy(update={"revision": expected + 1, "updated": now()})
            self._write("sessions", session.id, {"owner": owner, "session": session.model_dump()})
            return session

    def history(self, owner):
        items = []
        for path in (self.root / "sessions").glob("*.json"):
            row = json.loads(path.read_text())
            if row["owner"] == owner:
                s = row["session"]
                items.append(
                    {
                        "id": s["id"],
                        "updated": s["updated"],
                        "title": s["graph"]["title"],
                        "count": len(s["graph"]["nodes"]),
                    }
                )
        return sorted(items, key=lambda i: i["updated"], reverse=True)[:100]

    def reserve(self, owner, cap=40):
        with self.lock:
            day = now()[:10]
            row = self._read("usage", day) or {"total": 0, "owners": {}}
            if row["total"] >= 200 or row["owners"].get(owner, 0) >= cap:
                raise Limit()
            row["total"] += 1
            row["owners"][owner] = row["owners"].get(owner, 0) + 1
            self._write("usage", day, row)

    def cached(self, owner, key):
        row = self._read("cache", owner + key)
        if row and row["expires"] > time.time():
            return [Passage.model_validate(p) for p in row["passages"]]
        return None

    def cache(self, owner, key, passages):
        self._write(
            "cache",
            owner + key,
            {"expires": time.time() + 86400, "passages": [p.model_dump() for p in passages]},
        )

import asyncio
import json
import logging
import os
import re
import secrets
import time
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import metrics
from .catalog import example
from .config import Config
from .models import ResearchInput, Session
from .pipeline import Pipeline
from .postgres import PostgresStore
from .providers import ResearchError
from .store import Conflict, FileStore, Limit, now

log = logging.getLogger("burrow")


@dataclass
class Run:
    owner: str
    session_id: str
    events: list = field(default_factory=list)
    signal: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None
    committing: bool = False
    ended: float = 0

    def emit(self, kind, data):
        self.events.append((kind, data))
        self.signal.set()


class ExpandInput(BaseModel):
    node_id: str = Field(min_length=1, max_length=80)
    request_id: str = Field(pattern=r"^[a-zA-Z0-9-]{12,64}$")


class ShareInput(BaseModel):
    enabled: bool


def create_app(config=None):
    cfg = config or Config.load()
    store = PostgresStore(cfg.dsn) if cfg.dsn else FileStore(cfg.data)
    client = httpx.AsyncClient(
        timeout=12, headers={"User-Agent": "BurrowResearch/0.1 (educational knowledge graph)"}
    )
    pipeline = Pipeline(cfg, store, client)
    runs: dict[str, Run] = {}
    rate = {}
    admission = asyncio.Lock()

    @asynccontextmanager
    async def lifespan(app):
        yield
        tasks = [run.task for run in runs.values() if run.task and not run.task.done()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await client.aclose()

    app = FastAPI(title="Burrow", version="0.1.0", lifespan=lifespan)
    app.state.pipeline = pipeline
    app.state.store = store
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.origins),
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Burrow-Local", "Last-Event-ID"],
    )
    if not cfg.auth_url:
        app.add_middleware(
            TrustedHostMiddleware,
            allowed_hosts=["localhost", "127.0.0.1", "[::1]", "testserver", "api"],
        )

    @app.middleware("http")
    async def measure(request, call_next):
        start = time.monotonic()
        address = request.client.host if request.client else "local"
        if len(rate) > 2048:
            for key in list(rate):
                if not rate[key] or rate[key][-1] < start - 60:
                    del rate[key]
            if len(rate) > 2048 and address not in rate:
                return JSONResponse({"detail": "Server busy"}, 429)
        window = rate.setdefault(address, deque())
        while window and window[0] < start - 60:
            window.popleft()
        if len(window) >= 180:
            return JSONResponse({"detail": "Retry in one minute"}, 429)
        window.append(start)
        response = await call_next(request)
        route = getattr(request.scope.get("route"), "path", "unknown")
        metrics.LATENCY.labels(route).observe(time.monotonic() - start)
        metrics.REQUESTS.labels(route, str(response.status_code)).inc()
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    async def identity(
        authorization: str = Header(default=""), x_burrow_local: str = Header(default="")
    ):
        if cfg.auth_url:
            if not authorization.startswith("Bearer "):
                raise HTTPException(401, "Sign in to open your workspace")
            try:
                response = await client.get(
                    cfg.auth_url + "/auth/v1/user",
                    headers={"apikey": cfg.publishable_key, "Authorization": authorization},
                )
                if response.status_code in (401, 403):
                    raise HTTPException(401, "Your sign-in has expired")
                response.raise_for_status()
                return str(UUID(response.json()["id"]))
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                raise HTTPException(503, "Authentication service unavailable") from exc
        if not re.fullmatch(r"[0-9a-f]{64}", x_burrow_local):
            raise HTTPException(401, "Local workspace token required")
        return str(uuid5(NAMESPACE_URL, "burrow-local:" + x_burrow_local))

    owner_dependency = Depends(identity)

    @app.exception_handler(KeyError)
    async def missing(request, exc):
        return JSONResponse({"detail": "Research session or link was not found"}, 404)

    @app.exception_handler(Conflict)
    async def conflict(request, exc):
        return JSONResponse({"detail": "Session changed. Reopen it and retry."}, 409)

    @app.exception_handler(Limit)
    async def limit(request, exc):
        return JSONResponse({"detail": "Daily research allowance reached"}, 429)

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "auth": "supabase" if cfg.auth_url else "local",
            "source": cfg.source,
            "inference": cfg.inference,
            "ranking": "minilm" if cfg.model_path else "lexical",
        }

    @app.get("/api/example")
    def get_example():
        return example()

    @app.get("/api/sessions")
    def history(owner=owner_dependency):
        return store.history(owner)

    @app.get("/api/sessions/{sid}")
    def session(sid: UUID, owner=owner_dependency):
        return store.get(owner, str(sid))

    @app.get("/api/shared/{sid}")
    def shared(sid: UUID, authorization: str = Header(default="")):
        if not re.fullmatch(r"Share [A-Za-z0-9_-]{32,64}", authorization):
            raise HTTPException(404, "Link unavailable")
        return store.shared(str(sid), authorization[6:])

    @app.post("/api/sessions/{sid}/share")
    def share(sid: UUID, body: ShareInput, owner=owner_dependency):
        s = store.get(owner, str(sid))
        s.share_key = (s.share_key or secrets.token_urlsafe(32)) if body.enabled else None
        return store.save(owner, s, s.revision)

    async def execute(run, topic, session, parent):
        with metrics.ACTIVE.track_inprogress(), metrics.WORK.time():
            try:
                async with asyncio.timeout(100):
                    graph = await pipeline.run(
                        run.owner, topic, run.emit, session.graph if session else None, parent
                    )
                    result = Session(
                        id=run.session_id,
                        created=session.created if session else now(),
                        updated=now(),
                        share_key=session.share_key if session else None,
                        graph=graph,
                    )
                    run.committing = True
                    result = await asyncio.to_thread(
                        store.save, run.owner, result, session.revision if session else 0
                    )
                    run.emit("complete", {"session": result.model_dump()})
            except asyncio.CancelledError:
                run.emit("error", {"message": "Research cancelled"})
            except (ResearchError, Conflict, httpx.HTTPError, TimeoutError) as exc:
                message = (
                    str(exc)
                    if isinstance(exc, ResearchError)
                    else "Research could not finish. Reopen the session or retry."
                )
                run.emit("error", {"message": message})
            except Exception as exc:  # noqa: BLE001 -- always terminate the SSE stream on worker failure
                log.error(json.dumps({"event": "run_failed", "type": type(exc).__name__}))
                run.emit("error", {"message": "The research run failed. Please retry."})
            finally:
                run.ended = time.monotonic()
                run.signal.set()

    async def start(owner, request_id, topic, sid=None, parent=None):
        rid = str(uuid5(UUID(owner), request_id))
        sid = sid or rid
        async with admission:
            for key in list(runs):
                if runs[key].ended and runs[key].ended < time.monotonic() - 600:
                    del runs[key]
            if rid in runs:
                return {"run_id": rid, "session_id": runs[rid].session_id}
            run = Run(owner, sid)
            try:
                saved = await asyncio.to_thread(store.get, owner, sid)
            except KeyError:
                if parent:
                    raise
                saved = None
            if parent:
                node = next((n for n in saved.graph.nodes if n.id == parent), None)
                if not node:
                    raise KeyError(parent)
                if node.depth >= 3 or len(saved.graph.nodes) >= 40:
                    raise HTTPException(422, "Research depth or size limit reached")
                topic = saved.graph.title
            if saved and (not parent or node.expanded):
                run.emit("complete", {"session": saved.model_dump()})
                run.ended = time.monotonic()
            else:
                active = [r for r in runs.values() if not r.ended]
                if len(active) >= 4 or any(r.owner == owner for r in active):
                    raise HTTPException(429, "A research run is already active. Try again shortly.")
                await asyncio.to_thread(store.reserve, owner)
                run.task = asyncio.create_task(execute(run, topic, saved, parent))
            runs[rid] = run
        return {"run_id": rid, "session_id": sid}

    @app.post("/api/runs", status_code=202)
    async def research(body: ResearchInput, owner=owner_dependency):
        return await start(owner, body.request_id, body.topic)

    @app.post("/api/sessions/{sid}/expand", status_code=202)
    async def expand(sid: UUID, body: ExpandInput, owner=owner_dependency):
        return await start(owner, body.request_id, "", str(sid), body.node_id)

    def owned_run(rid, owner):
        run = runs.get(str(rid))
        if not run or run.owner != owner:
            raise KeyError(rid)
        return run

    @app.delete("/api/runs/{rid}", status_code=204)
    async def cancel(rid: UUID, owner=owner_dependency):
        run = owned_run(rid, owner)
        if run.task and not run.ended and not run.committing:
            run.task.cancel()
            await asyncio.gather(run.task, return_exceptions=True)
            if not run.ended:
                run.emit("error", {"message": "Research cancelled"})
                run.ended = time.monotonic()

    @app.get("/api/runs/{rid}/events")
    async def events(rid: UUID, owner=owner_dependency, last_event_id: int = Header(default=0, ge=0)):
        run = owned_run(rid, owner)

        async def stream():
            index = last_event_id
            while True:
                while index < len(run.events):
                    kind, data = run.events[index]
                    index += 1
                    yield f"id: {index}\nevent: {kind}\ndata: {json.dumps(data)}\n\n"
                if run.ended:
                    break
                run.signal.clear()
                try:
                    await asyncio.wait_for(run.signal.wait(), 10)
                except TimeoutError:
                    yield ": heartbeat\n\n"

        return StreamingResponse(
            stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
        )

    @app.get("/metrics", include_in_schema=False)
    def monitoring(authorization: str = Header(default="")):
        token = os.getenv("BURROW_METRICS_TOKEN")
        if not token or not secrets.compare_digest(authorization, "Bearer " + token):
            raise HTTPException(403, "Private metrics")
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app


app = create_app()

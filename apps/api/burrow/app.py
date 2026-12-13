import asyncio
import json
import logging
import os
import re
import secrets
import time
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request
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
GUEST_LIFETIME = 24 * 60 * 60


@dataclass(frozen=True)
class ResearchAccess:
    owner: str
    guest: bool = False


@dataclass
class Run:
    access: ResearchAccess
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


class BranchCandidate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    text: str = Field(min_length=1, max_length=2400)


class BranchComparison(BaseModel):
    question: str = Field(min_length=2, max_length=240)
    concept: str = Field(min_length=1, max_length=120)
    context: str = Field(min_length=1, max_length=2400)
    candidates: list[BranchCandidate] = Field(min_length=2, max_length=30)


def create_app(config=None):
    cfg = config or Config.load()
    store = PostgresStore(cfg.dsn) if cfg.dsn else FileStore(cfg.data)
    client = httpx.AsyncClient(
        timeout=12, headers={"User-Agent": "BurrowResearch/0.1 (educational knowledge graph)"}
    )
    pipeline = Pipeline(cfg, store, client)
    guest_pipeline = Pipeline(
        replace(
            cfg,
            source="wikipedia",
            inference="extractive",
            allow_paid=False,
            model_path=cfg.model_path if cfg.branch_model else "",
            branch_model="",
        ),
        None,
        client,
    )
    # Share only the CPU models. Guest research never receives the account store or providers.
    if cfg.branch_model:
        guest_pipeline.ranker = pipeline.ranker
        guest_pipeline.branch_model = pipeline.branch_model
    guests: dict[tuple[str, str], tuple[float, Session]] = {}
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
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Burrow-Local",
            "X-Burrow-Guest",
            "Last-Event-ID",
        ],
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

    def guest_owner(token):
        if not cfg.auth_url or not re.fullmatch(r"[0-9a-f]{64}", token):
            raise HTTPException(401, "Guest workspace token required")
        return str(uuid5(NAMESPACE_URL, "burrow-guest:" + token))

    async def research_access(
        authorization: str = Header(default=""),
        x_burrow_local: str = Header(default=""),
        x_burrow_guest: str = Header(default=""),
    ):
        if cfg.auth_url and x_burrow_guest:
            return ResearchAccess(guest_owner(x_burrow_guest), guest=True)
        return ResearchAccess(await identity(authorization, x_burrow_local))

    access_dependency = Depends(research_access)

    def guest_session(owner, sid):
        key = (owner, sid)
        expiry, result = guests.get(key, (0, None))
        if expiry <= time.monotonic():
            guests.pop(key, None)
            raise KeyError(sid)
        return result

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
            "branch_ranking": ("wikiqa" if pipeline.branch_model.uses_wikiqa else "synthetic")
            if pipeline.branch_model is not None
            else None,
        }

    @app.get("/api/example")
    def get_example():
        return example()

    if pipeline.branch_model is not None and not cfg.auth_url:
        comparison_slots = asyncio.Semaphore(2)

        @app.get("/api/branches/wikiqa")
        def wikiqa(owner=owner_dependency):
            # Only the local experiment serves the downloaded research examples.
            path = Path(".burrow/data/wikiqa-test.json")
            if not path.is_file() or not pipeline.branch_model.uses_wikiqa:
                raise HTTPException(404, "Train the WikiQA model locally to explore its test cases.")
            return Response(
                path.read_bytes(), media_type="application/json", headers={"Cache-Control": "no-store"}
            )

        @app.post("/api/branches/compare")
        async def compare(body: BranchComparison, owner=owner_dependency):
            if comparison_slots.locked():
                raise HTTPException(429, "Another comparison is running. Retry shortly.")
            async with comparison_slots:
                return await asyncio.to_thread(
                    pipeline.compare_branches,
                    body.question,
                    body.concept,
                    body.context,
                    [(c.title, c.text) for c in body.candidates],
                )

    @app.get("/api/sessions")
    def history(owner=owner_dependency):
        return store.history(owner)

    @app.get("/api/sessions/{sid}")
    async def session(sid: UUID, access=access_dependency):
        if access.guest:
            return guest_session(access.owner, str(sid))
        return await asyncio.to_thread(store.get, access.owner, str(sid))

    @app.post("/api/sessions/{sid}/save")
    async def save_guest(sid: UUID, owner=owner_dependency, x_burrow_guest: str = Header(default="")):
        guest = guest_owner(x_burrow_guest)
        saved_id = str(uuid5(UUID(owner), f"burrow-save:{guest}:{sid}"))
        try:
            return await asyncio.to_thread(store.get, owner, saved_id)
        except KeyError:
            temporary = guest_session(guest, str(sid))
        result = temporary.model_copy(update={"id": saved_id, "share_key": None})
        try:
            return await asyncio.to_thread(store.save, owner, result, 0)
        except Conflict:
            return await asyncio.to_thread(store.get, owner, saved_id)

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
        access = run.access
        with metrics.ACTIVE.track_inprogress(), metrics.WORK.time():
            try:
                async with asyncio.timeout(100):
                    runner = guest_pipeline if access.guest else pipeline
                    graph = await runner.run(
                        access.owner, topic, run.emit, session.graph if session else None, parent
                    )
                    result = Session(
                        id=run.session_id,
                        created=session.created if session else now(),
                        updated=now(),
                        share_key=session.share_key if session else None,
                        graph=graph,
                    )
                    run.committing = True
                    if access.guest:
                        result.revision = session.revision + 1 if session else 1
                        guests[(access.owner, result.id)] = (time.monotonic() + GUEST_LIFETIME, result)
                    else:
                        result = await asyncio.to_thread(
                            store.save, access.owner, result, session.revision if session else 0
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

    async def start(access, request_id, topic, address, sid=None, parent=None):
        rid = str(uuid5(UUID(access.owner), request_id))
        sid = sid or rid
        async with admission:
            for key in list(runs):
                if runs[key].ended and runs[key].ended < time.monotonic() - 600:
                    del runs[key]
            for key, (expiry, _) in list(guests.items()):
                if expiry <= time.monotonic():
                    del guests[key]
            if rid in runs:
                owned_run(rid, access)
                return {"run_id": rid, "session_id": runs[rid].session_id}
            run = Run(access, sid)
            try:
                if access.guest:
                    saved = guest_session(access.owner, sid)
                else:
                    saved = await asyncio.to_thread(store.get, access.owner, sid)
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
                if len(active) >= 4 or any(r.access == access for r in active):
                    raise HTTPException(429, "A research run is already active. Try again shortly.")
                if access.guest:
                    bucket = str(uuid5(NAMESPACE_URL, "burrow-guest-address:" + address))
                    await asyncio.to_thread(store.reserve, bucket, 6)
                else:
                    await asyncio.to_thread(store.reserve, access.owner)
                run.task = asyncio.create_task(execute(run, topic, saved, parent))
            runs[rid] = run
        return {"run_id": rid, "session_id": sid}

    @app.post("/api/runs", status_code=202)
    async def research(body: ResearchInput, request: Request, access=access_dependency):
        address = request.client.host if request.client else "local"
        return await start(access, body.request_id, body.topic, address)

    @app.post("/api/sessions/{sid}/expand", status_code=202)
    async def expand(sid: UUID, body: ExpandInput, request: Request, access=access_dependency):
        address = request.client.host if request.client else "local"
        return await start(access, body.request_id, "", address, str(sid), body.node_id)

    def owned_run(rid, access):
        run = runs.get(str(rid))
        if not run or run.access != access:
            raise KeyError(rid)
        return run

    @app.delete("/api/runs/{rid}", status_code=204)
    async def cancel(rid: UUID, access=access_dependency):
        run = owned_run(rid, access)
        if run.task and not run.ended and not run.committing:
            run.task.cancel()
            await asyncio.gather(run.task, return_exceptions=True)
            if not run.ended:
                run.emit("error", {"message": "Research cancelled"})
                run.ended = time.monotonic()

    @app.get("/api/runs/{rid}/events")
    async def events(rid: UUID, access=access_dependency, last_event_id: int = Header(default=0, ge=0)):
        run = owned_run(rid, access)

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

import asyncio
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from burrow.app import create_app
from burrow.catalog import example
from burrow.config import Config
from burrow.models import Graph, Passage
from burrow.providers import ResearchError, infer
from burrow.store import Conflict, FileStore, Limit
from fastapi.testclient import TestClient


@pytest.fixture()
def config(tmp_path):
    return Config(
        tmp_path, "", "", "", "wikipedia", "extractive", False, "", ("http://localhost:5173",)
    )


def begin(client, headers, topic="Webb"):
    body = {"topic": topic, "request_id": str(uuid4())}
    r = client.post("/api/runs", headers=headers, json=body)
    assert r.status_code == 202, r.text
    return body, r.json()


def finish(client, headers, run):
    response = client.get("/api/runs/" + run["run_id"] + "/events", headers=headers)
    blocks = response.text.strip().split("\n\n")
    assert "event: complete" in blocks[-1], response.text
    return json.loads(blocks[-1].split("data: ")[1])["session"]


ROOT = Path(__file__).resolve().parents[3]
REPORT = ROOT / "apps/web/src/branch-results.json"


def test_branch_dataset_and_results():
    data = (ROOT / "benchmarks/branches.json").read_bytes()
    report = json.loads(REPORT.read_text())
    assert report["training"]["dataset"] == hashlib.sha256(data).hexdigest()
    topics = json.loads(data)
    assert len({t["concept"] for t in topics}) == len(topics)
    test = {q["question"]: q["useful"] for t in topics if t["split"] == "test" for q in t["questions"]}
    assert len(test) == len(report["test"]["cases"])
    for case in report["test"]["cases"]:
        assert [case["candidates"][i]["title"] for i in case["useful"]] == test[case["question"]]
    for split in ("test", "webb"):
        cases = report[split]["cases"]
        for method in ("burrow", "minilm", "keyword"):
            for case in cases:
                assert sorted(case["order"][method]) == list(range(len(case["candidates"])))
            hits = sum(c["order"][method][0] in c["useful"] for c in cases)
            assert report[split]["summary"][method]["top1"] == round(hits / len(cases), 6)


@pytest.mark.parametrize(
    ("checkpoint", "report_name"),
    [("branch-ranker.pt", "branch-results.json"), ("wikiqa.pt", "wikiqa-results.json")],
)
def test_local_branch_expansion(config, monkeypatch, checkpoint, report_name):
    model_dir = ROOT / ".burrow/models"
    weights = model_dir / checkpoint
    if not weights.exists() or not (model_dir / "minilm/model.safetensors").exists():
        pytest.skip("Run the optional local branch training first")
    pytest.importorskip("torch")
    settings = replace(config, model_path=str(model_dir / "minilm"), branch_model=str(weights))
    report = json.loads(REPORT.with_name(report_name).read_text())
    case = report["test"]["cases"][0]
    inputs = {k: case[k] for k in ("question", "context", "concept", "candidates")}
    headers = {"X-Burrow-Local": "a" * 64}

    async def retrieve(client, settings, query):
        rows = (
            case["candidates"]
            if query == case["concept"]
            else [{"title": case["concept"], "text": case["context"]}]
        )
        return [
            Passage(
                title=row["title"],
                quote=row["text"],
                url=f"https://example.org/{i}",
                publisher="Fixture",
            )
            for i, row in enumerate(rows)
        ]

    monkeypatch.setattr("burrow.pipeline.retrieve", retrieve)
    with TestClient(create_app(settings)) as client:
        path = "/api/branches/compare"
        assert client.post(path, json=inputs).status_code == 401
        invalid = {**inputs, "candidates": case["candidates"] * 6}
        assert client.post(path, headers=headers, json=invalid).status_code == 422
        expected = {k: case["order"][k] for k in ("burrow", "minilm", "keyword")}
        assert client.post(path, headers=headers, json=inputs).json() == expected
        if checkpoint == "wikiqa.pt":
            local = "/api/branches/wikiqa"
            assert client.get(local).status_code == 401
            cases = client.get(local, headers=headers).json()
            assert len(cases) == report["training"]["splits"]["test"]["questions"]
            longest = max(cases, key=lambda c: len(c["candidates"]))
            assert (
                client.post(path, headers=headers, json=longest).json()["burrow"]
                == longest["order"]["burrow"]
            )
            for method, score in report["wikiqa"]["summary"].items():
                hits = sum(c["order"][method][0] in c["useful"] for c in cases)
                assert round(hits / len(cases), 6) == score["top1"]
        _, run = begin(client, headers, case["question"])
        session = finish(client, headers, run)
        root = session["graph"]["nodes"][0]
        expand = client.post(
            f"/api/sessions/{session['id']}/expand",
            headers=headers,
            json={"node_id": root["id"], "request_id": str(uuid4())},
        )
        graph = finish(client, headers, expand.json())["graph"]
        for node, i in zip(graph["nodes"][1:], case["order"]["burrow"][:3], strict=True):
            assert node["label"] == case["candidates"][i]["title"]
            assert node["method"] == "Branch ranker · Source excerpt"
            assert graph["sources"][node["citations"][0]]["quote"] == case["candidates"][i]["text"]


def test_private_ranker_configuration(monkeypatch):
    for name in ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "DATABASE_URL"):
        monkeypatch.setenv(name, "test")
    monkeypatch.setenv("BURROW_EMBEDDING_PATH", "minilm")
    monkeypatch.setenv("BURROW_BRANCH_MODEL", "wikiqa.pt")
    monkeypatch.setenv("BURROW_INFERENCE", "vt_arc")
    monkeypatch.setenv("VT_ARC_API_KEY", "test")
    monkeypatch.setenv("BURROW_ALLOW_PAID", "0")
    monkeypatch.setenv("BURROW_PUBLIC", "0")
    assert Config.load().branch_model == "wikiqa.pt"
    for name in ("BURROW_ALLOW_PAID", "BURROW_PUBLIC"):
        with monkeypatch.context() as env:
            env.setenv(name, "1")
            with pytest.raises(RuntimeError, match="Branch ranking"):
                Config.load()


def test_private_expand_share_revoke_and_replay(config):
    a, b = ({"X-Burrow-Local": x * 64} for x in "ab")
    with TestClient(create_app(config)) as c:
        assert c.get("/api/sessions").status_code == 401
        body, run = begin(c, a)
        session = finish(c, a, run)
        sid = session["id"]
        assert session["share_key"] is None
        assert c.post("/api/runs", headers=a, json=body).json() == run
        assert c.get("/api/sessions", headers=b).json() == []
        assert c.get("/api/sessions/" + sid, headers=b).status_code == 404
        assert c.get("/api/runs/" + run["run_id"] + "/events", headers=b).status_code == 404
        expand = c.post(
            f"/api/sessions/{sid}/expand",
            headers=a,
            json={"node_id": "mirrors", "request_id": str(uuid4())},
        )
        expanded = finish(c, a, expand.json())
        assert len(expanded["graph"]["nodes"]) == 8
        assert expanded["revision"] == 2
        key = c.post(f"/api/sessions/{sid}/share", headers=a, json={"enabled": True}).json()[
            "share_key"
        ]
        shared = c.get("/api/shared/" + sid, headers={"Authorization": "Share " + key}).json()
        assert shared["share_key"] is None and shared["graph"] == expanded["graph"]
        assert (
            c.post(f"/api/sessions/{sid}/share", headers=b, json={"enabled": False}).status_code == 404
        )
        c.post(f"/api/sessions/{sid}/share", headers=a, json={"enabled": False})
        assert c.get("/api/shared/" + sid, headers={"Authorization": "Share " + key}).status_code == 404
        assert c.get("/metrics").status_code == 403
    # Completed requests can be replayed even after a process restart.
    with TestClient(create_app(config)) as c:
        assert finish(c, a, c.post("/api/runs", headers=a, json=body).json())["id"] == sid


@pytest.mark.parametrize("ranked", [False, True])
def test_guest_run_stays_private_until_saved(config, monkeypatch, ranked):
    owner, other = str(uuid4()), str(uuid4())
    guest = {"X-Burrow-Guest": "a" * 64}
    stranger = {"X-Burrow-Guest": "b" * 64}
    account = {"Authorization": "Bearer " + owner}
    other_account = {"Authorization": "Bearer " + other}
    provider_settings = []

    async def auth_user(self, url, headers):
        assert url == "https://auth.example/auth/v1/user"
        return httpx.Response(
            200, json={"id": headers["Authorization"][7:]}, request=httpx.Request("GET", url)
        )

    async def retrieve(client, settings, query):
        provider_settings.append((settings.source, settings.inference, settings.allow_paid))
        rows = list(example().sources.values())
        return rows[:3] if len(provider_settings) == 1 else rows[3:]

    monkeypatch.setattr(httpx.AsyncClient, "get", auth_user)
    monkeypatch.setattr("burrow.app.PostgresStore", lambda dsn: FileStore(config.data))
    monkeypatch.setattr("burrow.pipeline.retrieve", retrieve)
    settings = replace(
        config,
        auth_url="https://auth.example",
        dsn="test",
        source="exa",
        inference="vt_arc",
        allow_paid=True,
    )
    if ranked:
        models = ROOT / ".burrow/models"
        if not (models / "wikiqa.pt").exists() or not (models / "minilm/model.safetensors").exists():
            pytest.skip("Requires locally trained WikiQA weights")
        pytest.importorskip("torch")
        settings = replace(
            settings,
            source="wikipedia",
            allow_paid=False,
            model_path=str(models / "minilm"),
            branch_model=str(models / "wikiqa.pt"),
        )
    with TestClient(create_app(settings)) as c:
        assert c.get("/api/branches/wikiqa", headers=account).status_code == 404
        assert c.post("/api/branches/compare", headers=account, json={}).status_code == 404
        assert c.get("/api/health").json()["branch_ranking"] == ("wikiqa" if ranked else None)
        _, run = begin(c, guest, "infrared astronomy")
        temp = finish(c, guest, run)
        sid = temp["id"]
        path = "/api/sessions/" + sid
        assert provider_settings == [("wikipedia", "extractive", False)]
        assert c.get(path, headers=guest).json() == temp
        assert c.get(path, headers=stranger).status_code == 404
        assert c.get("/api/runs/" + run["run_id"] + "/events", headers=stranger).status_code == 404
        assert c.get("/api/sessions", headers=guest).status_code == 401
        assert c.get("/api/sessions", headers=account).json() == []
        assert c.post(path + "/share", headers=guest, json={"enabled": True}).status_code == 401
        assert c.post(path + "/save", headers=guest).status_code == 401
        assert c.post(path + "/save", headers=account | stranger).status_code == 404

        expanded_run = c.post(
            path + "/expand",
            headers=guest,
            json={"node_id": temp["graph"]["nodes"][0]["id"], "request_id": str(uuid4())},
        )
        assert expanded_run.status_code == 202
        expanded = finish(c, guest, expanded_run.json())
        assert expanded["revision"] == 2
        if ranked:
            new = expanded["graph"]["nodes"][len(temp["graph"]["nodes"]) :]
            assert 1 <= len(new) <= 3
            assert all(n["method"] == "Branch ranker · Source excerpt" for n in new)
        saved = c.post(path + "/save", headers=account | guest).json()
        assert saved["graph"] == expanded["graph"]
        assert saved["id"] != sid
        assert c.post(path + "/save", headers=account | guest).json() == saved
        assert [entry["id"] for entry in c.get("/api/sessions", headers=account).json()] == [
            saved["id"]
        ]
        assert c.get("/api/sessions/" + saved["id"], headers=other_account).status_code == 404
        assert c.get("/api/sessions/" + saved["id"], headers=guest).status_code == 404

        for token in "cdef":
            finish(c, {"X-Burrow-Guest": token * 64}, begin(c, {"X-Burrow-Guest": token * 64})[1])
        assert (
            c.post(
                "/api/runs",
                headers=stranger,
                json={"topic": "Webb", "request_id": str(uuid4())},
            ).status_code
            == 429
        )

    with TestClient(create_app(settings)) as c:
        assert c.get(path, headers=guest).status_code == 404
        assert c.get("/api/sessions/" + saved["id"], headers=account).json() == saved


def test_network_research_cache_and_invalid_citations(config, monkeypatch):
    calls = []

    async def retrieve(client, config, query):
        calls.append(query)
        return list(example().sources.values())[:3]

    monkeypatch.setattr("burrow.pipeline.retrieve", retrieve)
    with TestClient(create_app(config)) as c:
        h = {"X-Burrow-Local": "d" * 64}
        for _ in range(2):
            _, run = begin(c, h, "infrared astronomy")
            result = finish(c, h, run)
            Graph.model_validate(result["graph"])
        assert calls == ["infrared astronomy"]
    graph = example().model_dump()
    graph["nodes"][0]["citations"] = ["made-up"]
    with pytest.raises(ValueError):
        Graph.model_validate(graph)


def test_quota_and_optimistic_save(config):
    store = FileStore(config.data)
    for _ in range(40):
        store.reserve("person")
    with pytest.raises(Limit):
        store.reserve("person")
    from burrow.models import Session

    s = Session(id=str(uuid4()), created="today", updated="today", graph=example())
    store.save("person", s, 0)
    with pytest.raises(Conflict):
        store.save("person", s, 0)


def test_provider_fallback_and_provenance(config, monkeypatch):
    p = next(iter(example().sources.values()))
    hosts = []
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test-only")

    def transport(request):
        hosts.append(request.url.host)
        if request.url.host != "api.openai.com":
            return httpx.Response(503)
        content = json.dumps(
            {
                "concepts": [
                    {"label": "Webb", "explanation": p.quote, "source": "S1", "relation": "describes"}
                ]
            }
        )
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
            assert (
                await infer(client, replace(config, inference="vllm", allow_paid=True), "Webb", [p])
            )[0].passage_id == p.id
        assert hosts == ["127.0.0.1", "api.openai.com"]
        hosts.clear()
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
            with pytest.raises(ResearchError):
                await infer(client, replace(config, inference="vllm"), "Webb", [p])
        assert hosts == ["127.0.0.1"]
        bad = httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "concepts": [
                                            {
                                                "label": "Fake",
                                                "explanation": "unsupported",
                                                "source": "S999",
                                                "relation": "describes",
                                            }
                                        ]
                                    }
                                )
                            }
                        }
                    ]
                },
            )
        )
        async with httpx.AsyncClient(transport=bad) as client:
            with pytest.raises(ResearchError):
                await infer(client, replace(config, inference="vllm"), "Webb", [p])

    asyncio.run(exercise())


def test_commercial_and_public_guards(monkeypatch):
    monkeypatch.setenv("BURROW_INFERENCE", "openai")
    monkeypatch.delenv("BURROW_ALLOW_PAID", raising=False)
    with pytest.raises(RuntimeError, match="Commercial"):
        Config.load()
    monkeypatch.setenv("BURROW_INFERENCE", "extractive")
    monkeypatch.setenv("BURROW_PUBLIC", "1")
    with pytest.raises(RuntimeError, match="Public"):
        Config.load()


def test_unavailable_model_finishes_with_source_excerpts(config, monkeypatch):
    passages = list(example().sources.values())[:2]

    async def retrieve(client, settings, query):
        return passages

    async def unavailable(*args):
        raise ResearchError("model unavailable")

    monkeypatch.setattr("burrow.pipeline.retrieve", retrieve)
    monkeypatch.setattr("burrow.pipeline.infer", unavailable)
    with TestClient(create_app(replace(config, inference="vllm"))) as client:
        headers = {"X-Burrow-Local": "e" * 64}
        _, run = begin(client, headers, "telescopes and heat")
        session = finish(client, headers, run)
        graph = Graph.model_validate(session["graph"])
        assert all(n.method == "Source excerpt" for n in graph.nodes)
        for node in graph.nodes:
            assert node.explanation in graph.sources[node.citations[0]].quote


def test_vt_arc_uses_only_its_own_key_and_evidence(config, monkeypatch):
    monkeypatch.setenv("BURROW_INFERENCE", "vt_arc")
    monkeypatch.setenv("BURROW_ALLOW_PAID", "0")
    monkeypatch.delenv("VT_ARC_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="VT_ARC_API_KEY"):
        Config.load()
    monkeypatch.setenv("VT_ARC_API_KEY", "test-campus")
    monkeypatch.setenv("OPENAI_API_KEY", "test-commercial")
    monkeypatch.delenv("VT_ARC_MODEL", raising=False)
    assert Config.load().inference == "vt_arc"
    p = next(iter(example().sources.values()))

    def respond(request):
        assert str(request.url) == "https://llm-api.arc.vt.edu/api/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-campus"
        assert json.loads(request.content)["model"] == "gpt-oss-120b"
        draft = {
            "concepts": [
                {
                    "label": "Webb",
                    "explanation": "Generated wording.",
                    "source": "S1",
                    "relation": "describes",
                }
            ]
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(draft)}}]})

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            finding = (await infer(client, replace(config, inference="vt_arc"), "Webb", [p]))[0]
            assert finding.method == "VT ARC · Model-selected passage"
            assert finding.evidence == finding.explanation and finding.evidence in p.quote
        destinations = []

        def busy(request):
            destinations.append(request.url.host)
            return httpx.Response(429)

        async with httpx.AsyncClient(transport=httpx.MockTransport(busy)) as client:
            with pytest.raises(ResearchError):
                await infer(client, replace(config, inference="vt_arc"), "Webb", [p])
        assert destinations == ["llm-api.arc.vt.edu"]

    asyncio.run(exercise())

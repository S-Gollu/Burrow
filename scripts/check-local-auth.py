"""Exercise a real local Supabase magic link, API authorization, and graph persistence."""

import html
import json
import re
import subprocess
import time
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
from burrow.app import create_app
from burrow.config import Config
from fastapi.testclient import TestClient


def local_settings():
    cli = subprocess.run(
        ["node_modules/.bin/supabase", "status", "-o", "json"], capture_output=True, check=True
    )
    settings = json.loads(cli.stdout)
    for name in ("API_URL", "DB_URL", "MAILPIT_URL"):
        if urlsplit(settings[name]).hostname not in {"localhost", "127.0.0.1"}:
            raise ValueError("This test accepts only local Supabase and Mailpit URLs")
    return settings


def sign_in(settings):
    address = f"burrow-{uuid4().hex[:12]}@example.test"
    api = settings["API_URL"]
    mail = settings["MAILPIT_URL"]
    response = httpx.post(
        api + "/auth/v1/otp",
        headers={"apikey": settings["PUBLISHABLE_KEY"]},
        json={"email": address, "create_user": True},
    )
    response.raise_for_status()
    for _ in range(30):
        messages = httpx.get(mail + "/api/v1/messages").json()["messages"]
        match = next((m for m in messages if any(t["Address"] == address for t in m["To"])), None)
        if match:
            break
        time.sleep(0.25)
    else:
        raise RuntimeError("Local magic-link email did not arrive")
    message = httpx.get(mail + "/api/v1/message/" + match["ID"]).json()
    links = re.findall(r'href="([^"]+)"', message["HTML"])
    verify = next(html.unescape(u) for u in links if u.startswith(api + "/auth/v1/verify?"))
    result = httpx.get(verify, follow_redirects=False)
    result.raise_for_status() if not result.is_redirect else None
    return parse_qs(urlsplit(result.headers["location"]).fragment)["access_token"][0]


if __name__ == "__main__":
    settings = local_settings()
    config = replace(
        Config.load(),
        auth_url=settings["API_URL"],
        publishable_key=settings["PUBLISHABLE_KEY"],
        dsn=settings["DB_URL"],
        allow_paid=False,
        source="wikipedia",
        inference="extractive",
    )
    token = sign_in(settings)
    other = {"Authorization": "Bearer " + sign_in(settings)}
    guest = {"X-Burrow-Guest": uuid4().hex + uuid4().hex}
    with TestClient(create_app(config)) as client:
        auth = {"Authorization": "Bearer " + token}
        assert client.get("/api/sessions", headers=auth).json() == []
        assert client.get("/api/sessions", headers={"X-Burrow-Local": "a" * 64}).status_code == 401
        job = client.post(
            "/api/runs", headers=guest, json={"topic": "Webb", "request_id": str(uuid4())}
        )
        assert job.status_code == 202
        stream = client.get("/api/runs/" + job.json()["run_id"] + "/events", headers=guest)
        assert "event: complete" in stream.text
        temporary = "/api/sessions/" + job.json()["session_id"]
        assert client.post(temporary + "/save", headers=guest).status_code == 401
        saved = client.post(temporary + "/save", headers=auth | guest)
        saved.raise_for_status()
        path = "/api/sessions/" + saved.json()["id"]
        assert client.get(path, headers=other).status_code == 404
        assert client.post(path + "/share", headers=other, json={"enabled": True}).status_code == 404

    # A fresh API has no guest or event state. Only the saved copy should survive.
    with TestClient(create_app(config)) as client:
        assert client.get(temporary, headers=guest).status_code == 404
        # PostgreSQL returns edges by endpoint. Node order and all evidence must persist.
        expected = saved.json()
        expected["graph"]["edges"].sort(key=lambda e: (e["source"], e["target"]))
        assert client.get(path, headers=auth).json() == expected
        assert client.get("/api/sessions", headers=auth).json()[0]["id"] == saved.json()["id"]
        share = client.post(path + "/share", headers=auth, json={"enabled": True})
        share.raise_for_status()
        link = "/api/shared/" + saved.json()["id"]
        reader = {"Authorization": "Share " + share.json()["share_key"]}
        assert client.get(link, headers=reader).json()["graph"] == expected["graph"]
        client.post(path + "/share", headers=auth, json={"enabled": False}).raise_for_status()
        assert client.get(link, headers=reader).status_code == 404
    print("Local email sign-in, guest save, account isolation, restart, sharing and revocation passed.")

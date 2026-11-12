"""Shared demo: no usable API key, paid and mutating routes denied by the backend, isolated data, and a
single-origin server that only serves the compiled frontend and the allowlisted API."""
from __future__ import annotations

import hashlib
import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.conftest import SAMPLE_DOCS, upload, wait_for_run

FAKE_KEY = "sk-ant-api03-" + "x" * 93


def _source_project(client) -> tuple[str, str]:
    """A sample-only project with a completed (mock) run, a private-document project, reviews and ledger rows."""
    pid = client.post("/api/projects", json={"name": "Samples", "question": "How is competition changing?"}).json()["id"]
    ids = [s["id"] for s in upload(client, pid, *SAMPLE_DOCS).json()["accepted"]]
    run = client.post(f"/api/projects/{pid}/analysis", json={"question": "How is competition changing?", "sourceIds": ids, "provider": "mock"}).json()["run"]
    assert wait_for_run(client, run["id"])["status"] == "completed"
    fid = client.get(f"/api/projects/{pid}").json()["findings"][0]["id"]
    client.put(f"/api/projects/{pid}/reviews/{fid}", json={"status": "verified", "note": "my private note", "by": "Owner"})
    other = client.post("/api/projects", json={"name": "Private client work"}).json()["id"]
    client.post(f"/api/projects/{other}/sources", files=[("files", ("confidential.txt", b"Confidential plan for the client. " * 40, "text/plain"))])
    return pid, other


@pytest.fixture
def demo(tmp_path, monkeypatch):
    """Builds a demo database from a populated original, then switches the process into demo mode."""
    from app import config
    from app.main import app

    with TestClient(app) as c:
        pid, other = _source_project(c)
    original = config.settings.db_path
    digest = hashlib.sha256(original.read_bytes()).hexdigest()

    import importlib.util

    spec = importlib.util.spec_from_file_location("make_demo_data", config.BACKEND_DIR / "scripts" / "make_demo_data.py")
    mdd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mdd)
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    monkeypatch.setenv("MERIDIAN_DEMO_MODE", "")  # registers the variable so build()'s change is undone after the test
    kept = mdd.build(original, tmp_path / "demo")
    assert kept == [pid]
    monkeypatch.setenv("MERIDIAN_DEMO_MODE", "true")
    monkeypatch.setenv("MERIDIAN_DATA_DIR", str(tmp_path / "demo"))
    config.reload_settings()
    return {"pid": pid, "other": other, "original": original, "digest": digest, "demo_db": tmp_path / "demo" / "meridian.sqlite3"}


def test_demo_mode_has_no_usable_key(demo, monkeypatch):
    import os

    from app import config
    from app.llm import anthropic_client

    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    s = config.reload_settings()
    assert s.demo_mode and s.anthropic_api_key is None and not s.ai_configured and not s.allow_mock
    assert "ANTHROPIC_API_KEY" not in os.environ
    with pytest.raises(anthropic_client.LLMError):
        anthropic_client._client()


def test_demo_mode_refuses_the_original_data_directory(monkeypatch):
    from app import config

    with monkeypatch.context() as m:  # undone before the shared fixture reloads settings
        m.setenv("MERIDIAN_DEMO_MODE", "true")
        m.setenv("MERIDIAN_DATA_DIR", str(config.DEFAULT_DATA_DIR))
        with pytest.raises(RuntimeError):
            config.reload_settings()


def test_demo_data_contains_only_the_synthetic_project(demo):
    conn = sqlite3.connect(demo["demo_db"])
    assert [r[0] for r in conn.execute("SELECT id FROM projects")] == [demo["pid"]]
    for t in ("reviews", "contradiction_reviews", "timings", "evaluations", "spend_ledger"):
        assert conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] == 0, t
    assert conn.execute("SELECT COUNT(*) FROM runs WHERE status='completed'").fetchone()[0] == 1
    raw = demo["demo_db"].read_bytes()
    assert b"Confidential plan" not in raw and b"my private note" not in raw
    assert hashlib.sha256(demo["original"].read_bytes()).hexdigest() == demo["digest"]


PAID_OR_MUTATING = [
    ("POST", "/api/projects/{pid}/analysis", {"question": "q", "sourceIds": ["D1"], "provider": "anthropic", "confirmedMaxCostUsd": 1}),
    ("POST", "/api/projects/{pid}/analysis", {"question": "q", "sourceIds": ["D1"], "provider": "mock"}),
    ("POST", "/api/projects/{pid}/analysis/estimate", {"question": "q", "sourceIds": ["D1"], "exact": True}),
    ("POST", "/api/runs/{run}/revalidate", None),
    ("POST", "/api/ai/check", None),
    ("POST", "/api/ai/schema-probe", {"confirmedMaxCostUsd": 1}),
    ("POST", "/api/projects", {"name": "x"}),
    ("PATCH", "/api/projects/{pid}", {"name": "x"}),
    ("DELETE", "/api/projects/{pid}", None),
    ("POST", "/api/projects/{pid}/questions", {"question": "x", "owner": "y"}),
    ("PATCH", "/api/projects/{pid}/sources/D1", {"title": "x"}),
    ("DELETE", "/api/projects/{pid}/sources/D1", None),
    ("POST", "/api/projects/{pid}/analysis/", None),
    ("GET", "/docs", None),
    ("GET", "/openapi.json", None),
]


def test_paid_and_mutating_routes_are_denied(demo, monkeypatch):
    import anthropic

    from app.main import app

    def boom(*a, **k):
        raise AssertionError("an Anthropic client was created in demo mode")

    monkeypatch.setattr(anthropic, "Anthropic", boom)
    with TestClient(app) as c:
        run = c.get(f"/api/projects/{demo['pid']}").json()["analysis"]["run"]["id"]
        for method, path, body in PAID_OR_MUTATING:
            url = path.format(pid=demo["pid"], run=run)
            r = c.request(method, url, json=body)
            assert r.status_code in (403, 404), (method, url, r.status_code)
            if url.startswith("/api/"):
                assert r.status_code == 403 and "demo" in r.json()["detail"].lower(), (method, url)
        r = c.post(f"/api/projects/{demo['pid']}/sources", files=[("files", ("a.txt", b"hello " * 50, "text/plain"))])
        assert r.status_code == 403
        assert "disabled for invited visitors" in c.post(f"/api/projects/{demo['pid']}/analysis", json={}).json()["detail"]
        assert len(c.get(f"/api/projects/{demo['pid']}/runs").json()) == 1
    assert hashlib.sha256(demo["original"].read_bytes()).hexdigest() == demo["digest"]


def test_reading_and_reviews_work_on_demo_data(demo):
    from app.main import app

    with TestClient(app) as c:
        cfg = c.get("/api/config").json()
        assert cfg["demoMode"] is True and cfg["aiConfigured"] is False and cfg["mockAllowed"] is False
        assert [p["id"] for p in c.get("/api/projects").json()] == [demo["pid"]]
        assert c.get(f"/api/projects/{demo['other']}").status_code == 404
        view = c.get(f"/api/projects/{demo['pid']}").json()
        assert view["findings"] and view["sources"]
        fid = view["findings"][0]["id"]
        assert c.put(f"/api/projects/{demo['pid']}/reviews/{fid}", json={"status": "flagged", "by": "Visitor"}).status_code == 200
        assert c.get(f"/api/projects/{demo['pid']}/reviews").json()["reviews"][fid]["status"] == "flagged"
        assert c.get(f"/api/projects/{demo['pid']}/sources/D1").status_code == 200
        assert c.get("/api/usage").json()["recordedUsd"] == 0
        assert c.delete(f"/api/projects/{demo['pid']}/reviews").status_code == 200
    assert hashlib.sha256(demo["original"].read_bytes()).hexdigest() == demo["digest"]


@pytest.fixture
def gateway(demo, tmp_path):
    from app.demo_gateway import create_gateway
    from app.main import app

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>Meridian</title>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    (dist / "assets" / "app.js.map").write_text("{}")
    (dist / ".env").write_text("ANTHROPIC_API_KEY=" + FAKE_KEY)
    (dist / "favicon.svg").write_text("<svg/>")
    with TestClient(create_gateway(app, dist), base_url="https://demo.example") as c:
        yield c


def test_gateway_serves_only_compiled_frontend(gateway, demo):
    r = gateway.get("/")
    assert r.status_code == 200 and "Meridian" in r.text and r.headers["content-type"].startswith("text/html")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"] and r.headers["x-content-type-options"] == "nosniff"
    assert "server" not in r.headers
    assert gateway.get("/assets/app.js").headers["content-type"].startswith("text/javascript")
    assert gateway.get("/canvas").text == r.text  # client-side route
    for path in ("/.env", "/assets/app.js.map", "/meridian.sqlite3", "/demo_data/meridian.sqlite3", "/backend/.env", "/app/config.py",
                 "/../backend/.env", "/%2e%2e/backend/.env", "/package.json", "/vite.config.ts", "/src/main.tsx", "/index.html.bak"):
        r = gateway.get(path)
        assert r.status_code == 404 or (r.status_code == 200 and r.text.startswith("<!doctype html><title>Meridian")), path
        assert "sk-ant" not in r.text and "ANTHROPIC" not in r.text, path
    for path in ("/.git/config", "/@vite/client", "/@fs/etc/passwd", "/.well-known/x"):
        assert gateway.get(path).status_code == 404, path
    assert gateway.post("/").status_code == 405
    for path in ("/docs", "/openapi.json", "/redoc"):
        assert "openapi" not in gateway.get(path).text.lower()


def test_gateway_api_is_same_origin_and_denies_paid_routes(gateway, demo):
    r = gateway.get("/api/config")
    assert r.json()["demoMode"] is True and r.headers["cache-control"] == "no-store"
    assert gateway.post(f"/api/projects/{demo['pid']}/analysis", json={}).status_code == 403
    assert gateway.post("/api/ai/check").status_code == 403
    assert gateway.get("/api/openapi.json").status_code == 403


def test_gateway_refuses_websockets(gateway):
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with gateway.websocket_connect("/api/ws") as ws:
            ws.receive_text()

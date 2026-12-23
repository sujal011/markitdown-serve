"""Tests for /, /health, and PUT /process API contract."""

from fastapi.testclient import TestClient

from markitdown_serve.app import create_app
from markitdown_serve.settings import Settings


def _make_client(**overrides: object) -> TestClient:
    defaults: dict[str, object] = {
        "api_key": "test-secret",
        "ocr_enabled": False,
        "max_file_size_bytes": 1024 * 1024,
    }
    defaults.update(overrides)
    return TestClient(create_app(Settings(**defaults)))  # type: ignore[arg-type]


def test_root_and_health() -> None:
    client = _make_client()

    root = client.get("/")
    assert root.status_code == 200
    body = root.json()
    assert body["service"] == "markitdown-serve"
    assert body["process_endpoint"] == "PUT /process"
    assert body["ocr_enabled"] is False
    assert "X-Request-ID" in root.headers

    health = client.get("/health")
    assert health.status_code == 200
    h = health.json()
    assert h["status"] == "ok"
    assert h["auth_required"] is True
    assert h["ocr_status"] == "disabled"
    assert h["llm_model"] is None


def test_process_html_returns_markdown_and_metadata() -> None:
    client = _make_client()
    html = b"<html><head><title>Demo</title></head><body><h1>Title</h1><p>Hello.</p></body></html>"

    resp = client.put(
        "/process",
        content=html,
        headers={
            "Authorization": "Bearer test-secret",
            "Content-Type": "text/html; charset=utf-8",
            "X-Filename": "abc_my%20doc.html",
            "X-OpenWebUI-User-Email": "alice@example.com",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "# Title" in data["page_content"]
    assert "Hello." in data["page_content"]
    meta = data["metadata"]
    assert meta["source"] == "markitdown"
    assert meta["filename"] == "abc_my doc.html"
    assert meta["mimetype"] == "text/html"
    assert meta["title"] == "Demo"
    assert meta["ocr_enabled"] is False
    assert isinstance(meta["duration_ms"], float)


def test_process_rejects_empty_body() -> None:
    client = _make_client()
    resp = client.put(
        "/process",
        content=b"",
        headers={"Authorization": "Bearer test-secret", "Content-Type": "text/plain"},
    )
    assert resp.status_code == 400


def test_process_rejects_oversized_body() -> None:
    client = _make_client(max_file_size_bytes=64)
    resp = client.put(
        "/process",
        content=b"x" * 128,
        headers={"Authorization": "Bearer test-secret", "Content-Type": "text/plain"},
    )
    assert resp.status_code == 413


def test_x_original_name_takes_precedence_over_x_filename() -> None:
    client = _make_client()
    resp = client.put(
        "/process",
        content=b"Hello world",
        headers={
            "Authorization": "Bearer test-secret",
            "Content-Type": "text/plain",
            "X-Filename": "id_old.txt",
            "X-Original-Name": "subdir/real%20name.txt",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["metadata"]["filename"] == "real name.txt"

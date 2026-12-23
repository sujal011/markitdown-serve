"""Tests for Bearer token authentication on PUT /process."""

from fastapi.testclient import TestClient

from markitdown_serve.app import create_app
from markitdown_serve.settings import Settings


def test_missing_authorization_returns_401() -> None:
    client = TestClient(create_app(Settings(api_key="super-secret", ocr_enabled=False)))
    resp = client.put("/process", content=b"hi", headers={"Content-Type": "text/plain"})
    assert resp.status_code == 401
    assert resp.headers.get("www-authenticate") == "Bearer"


def test_invalid_bearer_token_returns_401() -> None:
    client = TestClient(create_app(Settings(api_key="super-secret", ocr_enabled=False)))
    resp = client.put(
        "/process",
        content=b"hi",
        headers={"Authorization": "Bearer wrong-token", "Content-Type": "text/plain"},
    )
    assert resp.status_code == 401


def test_non_bearer_scheme_returns_401() -> None:
    client = TestClient(create_app(Settings(api_key="super-secret", ocr_enabled=False)))
    resp = client.put(
        "/process",
        content=b"hi",
        headers={"Authorization": "Basic abcdef", "Content-Type": "text/plain"},
    )
    assert resp.status_code == 401


def test_empty_api_key_allows_unauthenticated_access() -> None:
    client = TestClient(create_app(Settings(api_key="", ocr_enabled=False)))
    resp = client.put("/process", content=b"hello", headers={"Content-Type": "text/plain"})
    assert resp.status_code == 200
    assert "hello" in resp.json()["page_content"]

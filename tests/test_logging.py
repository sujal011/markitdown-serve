"""Tests for request correlation logging and secret redaction."""

import logging

import pytest
from fastapi.testclient import TestClient

from markitdown_serve.app import create_app
from markitdown_serve.settings import Settings


def test_request_logs_include_correlation_id_and_redact_token(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_token = "very-sensitive-bearer-token-value"
    client = TestClient(create_app(Settings(api_key=secret_token, ocr_enabled=False)))

    with caplog.at_level(logging.INFO, logger="markitdown_serve"):
        resp = client.put(
            "/process",
            content=b"Sample text",
            headers={
                "Authorization": f"Bearer {secret_token}",
                "Content-Type": "text/plain",
                "X-Filename": "report.txt",
                "X-Request-ID": "req-abc-123",
            },
        )

    assert resp.status_code == 200
    assert resp.headers["X-Request-ID"] == "req-abc-123"
    messages = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "REQ id=req-abc-123" in messages
    assert "PROCESS id=req-abc-123 start" in messages
    assert "PROCESS id=req-abc-123 done" in messages
    assert "RES id=req-abc-123" in messages
    assert "auth=bearer" in messages
    assert secret_token not in messages


def test_health_check_not_logged_by_default(caplog: pytest.LogCaptureFixture) -> None:
    client = TestClient(
        create_app(Settings(api_key="", ocr_enabled=False, log_health_checks=False))
    )
    with caplog.at_level(logging.INFO, logger="markitdown_serve"):
        resp = client.get("/health")
    assert resp.status_code == 200
    messages = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "GET /health" not in messages

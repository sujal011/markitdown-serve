"""Structured logging setup, HTTP request middleware, and LLM OCR httpx hooks."""

from __future__ import annotations

import logging
import posixpath
import time
import uuid
from urllib.parse import unquote

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import Response

logger = logging.getLogger("markitdown_serve")
ocr_logger = logging.getLogger("markitdown_serve.ocr_llm")


def configure_logging(log_level: str) -> None:
    """Configure root logging format and level."""
    logging.basicConfig(
        level=getattr(logging, log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )


def clean_filename(raw_filename: str | None) -> str | None:
    """URL-decode and strip directory components from an incoming filename header."""
    if not raw_filename:
        return None
    decoded = unquote(raw_filename).replace("\\", "/")
    name = posixpath.basename(decoded).strip()
    return name or None


def log_llm_request(request: httpx.Request) -> None:
    """Log outgoing LLM OCR request metadata without credentials or image payloads."""
    request.extensions["start_time"] = time.perf_counter()
    ocr_logger.info(
        "LLM OCR request -> method=%s url=%s content_length=%s",
        request.method,
        request.url,
        request.headers.get("content-length", "-"),
    )


def log_llm_response(response: httpx.Response) -> None:
    """Log incoming LLM OCR response status and latency."""
    started = response.request.extensions.get("start_time")
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1) if started else -1.0
    level = logging.INFO if response.is_success else logging.WARNING
    ocr_logger.log(
        level,
        "LLM OCR response <- method=%s url=%s status=%d duration_ms=%.1f",
        response.request.method,
        response.request.url,
        response.status_code,
        elapsed_ms,
    )


def install_request_logging(app: FastAPI, *, log_health_checks: bool = False) -> None:
    """Attach HTTP request/response correlation logging middleware to the FastAPI app."""

    @app.middleware("http")
    async def log_requests(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        request.state.request_id = request_id
        path = request.url.path
        should_log = (path != "/health") or log_health_checks

        client_ip = request.client.host if request.client else "-"
        auth_header = request.headers.get("authorization") or ""
        if auth_header.lower().startswith("bearer "):
            auth_scheme = "bearer"
        elif auth_header:
            auth_scheme = "other"
        else:
            auth_scheme = "none"

        raw_filename = request.headers.get("x-original-name") or request.headers.get("x-filename")
        filename = clean_filename(raw_filename) or "-"
        user_ref = (
            request.headers.get("x-openwebui-user-email")
            or request.headers.get("x-openwebui-user-id")
            or "-"
        )
        user_role = request.headers.get("x-openwebui-user-role") or "-"

        started = time.perf_counter()
        if should_log:
            logger.info(
                "REQ id=%s %s %s client=%s content_type=%s content_length=%s "
                "auth=%s file=%s user=%s role=%s",
                request_id,
                request.method,
                path,
                client_ip,
                request.headers.get("content-type", "-"),
                request.headers.get("content-length", "-"),
                auth_scheme,
                filename,
                user_ref,
                user_role,
            )

        try:
            response = await call_next(request)
        except Exception:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
            logger.exception(
                "RES id=%s %s %s status=500 duration_ms=%.1f client=%s file=%s",
                request_id,
                request.method,
                path,
                elapsed_ms,
                client_ip,
                filename,
            )
            raise

        response.headers["X-Request-ID"] = request_id
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        if should_log:
            level = logging.INFO if response.status_code < 400 else logging.WARNING
            logger.log(
                level,
                "RES id=%s %s %s status=%d duration_ms=%.1f client=%s file=%s",
                request_id,
                request.method,
                path,
                response.status_code,
                elapsed_ms,
                client_ip,
                filename,
            )
        return response

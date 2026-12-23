"""FastAPI app exposing MarkItDown (+ LLM OCR) via Open WebUI's External Extraction API."""

from __future__ import annotations

import hmac
import io
import mimetypes
import posixpath
import time
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from markitdown import (
    FileConversionException,
    ResourceLimitExceeded,
    StreamInfo,
    UnsupportedFormatException,
)
from markitdown.__about__ import __version__ as MARKITDOWN_VERSION

from . import __version__
from .converters import build_markitdown
from .logging_config import clean_filename, configure_logging, install_request_logging, logger
from .settings import Settings


def _clean_mimetype(content_type: str | None) -> str | None:
    if not content_type:
        return None
    mime = content_type.split(";", 1)[0].strip().lower()
    if not mime or mime == "application/octet-stream":
        return None
    return mime


def _build_stream_info(mimetype: str | None, filename: str | None) -> StreamInfo:
    extension: str | None = None
    if filename:
        _, ext = posixpath.splitext(filename)
        if ext:
            extension = ext.lower()
    if not extension and mimetype:
        guessed_ext = mimetypes.guess_extension(mimetype)
        if guessed_ext:
            extension = guessed_ext.lower()
    return StreamInfo(mimetype=mimetype, extension=extension, filename=filename)


def _verify_auth(authorization: str | None, expected_key: str, request_id: str) -> None:
    if not expected_key:
        return
    if not authorization:
        logger.warning("AUTH id=%s rejected: missing Authorization header", request_id)
        raise HTTPException(
            status_code=401,
            detail="Missing Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(token.strip(), expected_key):
        logger.warning("AUTH id=%s rejected: invalid Bearer token", request_id)
        raise HTTPException(
            status_code=401,
            detail="Invalid Bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def _read_body_limited(request: Request, max_bytes: int) -> bytes:
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            declared = int(content_length)
        except ValueError:
            declared = -1
        if declared > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB",
            )

    buffer = bytearray()
    async for chunk in request.stream():
        if not chunk:
            continue
        buffer.extend(chunk)
        if len(buffer) > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB",
            )
    return bytes(buffer)


def create_app(cfg: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = cfg if cfg is not None else Settings.from_env()
    configure_logging(settings.log_level)

    md_converter, ocr_active, ocr_status = build_markitdown(settings)

    app = FastAPI(
        title="markitdown-serve",
        description="Open WebUI External Extraction API backed by MarkItDown and LLM Vision OCR",
        version=__version__,
    )
    install_request_logging(app, log_health_checks=settings.log_health_checks)

    def _convert_bytes(data: bytes, stream_info: StreamInfo) -> tuple[str, str | None]:
        result = md_converter.convert_stream(io.BytesIO(data), stream_info=stream_info)
        return result.text_content or "", result.title

    @app.get("/")
    async def root() -> dict[str, Any]:
        return {
            "service": "markitdown-serve",
            "version": __version__,
            "markitdown_version": MARKITDOWN_VERSION,
            "process_endpoint": "PUT /process",
            "health_endpoint": "GET /health",
            "ocr_enabled": ocr_active,
            "ocr_status": ocr_status,
        }

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "markitdown_version": MARKITDOWN_VERSION,
            "ocr_enabled": ocr_active,
            "ocr_status": ocr_status,
            "llm_model": settings.llm_model if ocr_active else None,
            "llm_base_url": (
                settings.llm_base_url or "https://api.openai.com/v1" if ocr_active else None
            ),
            "auth_required": bool(settings.api_key),
        }

    @app.put("/process")
    async def process_document(
        request: Request,
        authorization: str | None = Header(default=None),
        content_type: str | None = Header(default=None),
        x_filename: str | None = Header(default=None),
        x_original_name: str | None = Header(default=None),
        x_openwebui_user_email: str | None = Header(default=None),
        x_openwebui_user_id: str | None = Header(default=None),
    ) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "-")
        _verify_auth(authorization, settings.api_key, request_id)

        file_bytes = await _read_body_limited(request, settings.max_file_size_bytes)
        if not file_bytes:
            logger.warning("PROCESS id=%s rejected: empty request body", request_id)
            raise HTTPException(status_code=400, detail="Empty request body")

        filename = clean_filename(x_original_name or x_filename)
        mimetype = _clean_mimetype(content_type)
        stream_info = _build_stream_info(mimetype, filename)
        user_ref = x_openwebui_user_email or x_openwebui_user_id or "-"

        logger.info(
            "PROCESS id=%s start file=%s mimetype=%s ext=%s bytes=%d ocr=%s user=%s",
            request_id,
            filename or "<unnamed>",
            mimetype or "auto",
            stream_info.extension or "-",
            len(file_bytes),
            ocr_active,
            user_ref,
        )

        started = time.perf_counter()
        try:
            page_content, title = await run_in_threadpool(_convert_bytes, file_bytes, stream_info)
        except ResourceLimitExceeded as exc:
            logger.warning(
                "PROCESS id=%s resource limit exceeded file=%s: %s",
                request_id,
                filename or "<unnamed>",
                exc,
            )
            raise HTTPException(status_code=413, detail=str(exc)) from exc
        except UnsupportedFormatException as exc:
            logger.warning(
                "PROCESS id=%s unsupported format file=%s mimetype=%s: %s",
                request_id,
                filename or "<unnamed>",
                mimetype,
                exc,
            )
            raise HTTPException(status_code=415, detail=str(exc)) from exc
        except FileConversionException as exc:
            logger.exception(
                "PROCESS id=%s conversion failed file=%s mimetype=%s",
                request_id,
                filename or "<unnamed>",
                mimetype,
            )
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:
            logger.exception(
                "PROCESS id=%s unexpected error file=%s mimetype=%s",
                request_id,
                filename or "<unnamed>",
                mimetype,
            )
            raise HTTPException(
                status_code=500, detail=f"Document conversion failed: {exc}"
            ) from exc

        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        logger.info(
            "PROCESS id=%s done file=%s mimetype=%s bytes=%d chars=%d "
            "title=%r ocr=%s duration_ms=%.1f user=%s",
            request_id,
            filename or "<unnamed>",
            mimetype or "auto",
            len(file_bytes),
            len(page_content),
            title,
            ocr_active,
            elapsed_ms,
            user_ref,
        )

        metadata: dict[str, Any] = {
            "source": "markitdown",
            "ocr_enabled": ocr_active,
            "duration_ms": elapsed_ms,
        }
        if filename:
            metadata["filename"] = filename
        if mimetype:
            metadata["mimetype"] = mimetype
        if ocr_active and settings.llm_model:
            metadata["ocr_model"] = settings.llm_model
        if title:
            metadata["title"] = title

        return JSONResponse(content={"page_content": page_content, "metadata": metadata})

    return app


app = create_app()

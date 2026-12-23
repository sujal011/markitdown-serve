"""MarkItDown factory and Mermaid-safe Office OCR converter subclasses."""

from __future__ import annotations

import html as html_lib
import re
import uuid
from typing import Any, BinaryIO

import httpx
from markitdown import DocumentConverterResult, MarkItDown, StreamInfo
from markitdown_ocr._docx_converter_with_ocr import DocxConverterWithOCR
from markitdown_ocr._limits import OCRLimits
from markitdown_ocr._ocr_service import LLMVisionOCRService
from markitdown_ocr._pptx_converter_with_ocr import PptxConverterWithOCR
from markitdown_ocr._xlsx_converter_with_ocr import XlsxConverterWithOCR
from openai import OpenAI

from .logging_config import log_llm_request, log_llm_response, logger
from .settings import Settings

_OCR_WRAPPER_RE = re.compile(
    r"^<p><em>\[Image OCR\]<br>(.*)<br>\[End OCR\]</em></p>$",
    re.DOTALL,
)
_FENCED_BLOCK_RE = re.compile(r"```[a-zA-Z0-9_-]*\r?\n.*?```", re.DOTALL)


def protect_fenced_blocks(
    fragment: str | None,
    store: dict[str, str],
    nonce: str,
) -> str | None:
    """Keep fenced code blocks (e.g. ```mermaid) intact across HTML->Markdown conversion."""
    if not fragment or "```" not in fragment:
        return fragment

    match = _OCR_WRAPPER_RE.match(fragment.strip())
    if not match:
        return fragment

    raw_text = html_lib.unescape(match.group(1).replace("<br>", "\n"))
    if not _FENCED_BLOCK_RE.search(raw_text):
        return fragment

    parts: list[str] = ["<p><em>[Image OCR]</em></p>"]
    pos = 0
    for block_match in _FENCED_BLOCK_RE.finditer(raw_text):
        before = raw_text[pos : block_match.start()].strip()
        if before:
            parts.append(f"<p>{html_lib.escape(before).replace(chr(10), '<br>')}</p>")
        token = f"MKDMD{nonce}{len(store)}END"
        store[token] = block_match.group(0).strip()
        parts.append(f"<p>{token}</p>")
        pos = block_match.end()

    after = raw_text[pos:].strip()
    if after:
        parts.append(f"<p>{html_lib.escape(after).replace(chr(10), '<br>')}</p>")
    parts.append("<p><em>[End OCR]</em></p>")
    return "".join(parts)


def restore_fenced_blocks(
    result: DocumentConverterResult,
    store: dict[str, str],
) -> DocumentConverterResult:
    """Restore raw fenced code blocks after HTML->Markdown conversion."""
    if not store:
        return result
    markdown = result.markdown
    for token, raw_block in store.items():
        markdown = markdown.replace(token, f"\n\n{raw_block}\n\n")
    markdown = re.sub(r"\n{3,}", "\n\n", markdown).strip()
    return DocumentConverterResult(markdown=markdown, title=result.title)


class _MermaidSafeMixin:
    """Preserves fenced code blocks (e.g. Mermaid) in Office OCR output."""

    def convert(
        self,
        file_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,
    ) -> DocumentConverterResult:
        store: dict[str, str] = {}
        kwargs["_adapter_code_blocks"] = store
        kwargs["_adapter_block_nonce"] = uuid.uuid4().hex[:8].upper()
        result = super().convert(file_stream, stream_info, **kwargs)  # type: ignore[misc]
        return restore_fenced_blocks(result, store)

    def _image_to_html(
        self,
        image_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,
    ) -> str | None:
        fragment = super()._image_to_html(image_stream, stream_info, **kwargs)  # type: ignore[misc]
        store = kwargs.get("_adapter_code_blocks")
        nonce = kwargs.get("_adapter_block_nonce")
        if store is None or not nonce:
            return fragment
        return protect_fenced_blocks(fragment, store, nonce)


class MermaidSafeDocxConverter(_MermaidSafeMixin, DocxConverterWithOCR):
    """DOCX OCR converter that preserves fenced code blocks."""


class MermaidSafeXlsxConverter(_MermaidSafeMixin, XlsxConverterWithOCR):
    """XLSX OCR converter that preserves fenced code blocks."""


class MermaidSafePptxConverter(_MermaidSafeMixin, PptxConverterWithOCR):
    """Routes PPTX images through the OCR HTML hook instead of single-line alt text.

    Core PptxConverter strips \\r, \\n, [ and ] from llm_caption() alt text,
    which destroys multi-line Mermaid blocks. Skipping llm_caption() ensures
    every slide image goes through _image_to_html with full multi-line Markdown.
    """

    def _convert_picture_to_markdown(self, shape: Any, **kwargs: Any) -> str:
        ocr_service = kwargs.get("ocr_service") or self.ocr_service
        if ocr_service is not None:
            kwargs = {k: v for k, v in kwargs.items() if k not in ("llm_client", "llm_model")}
        return super()._convert_picture_to_markdown(shape, **kwargs)


def register_mermaid_safe_converters(
    md: MarkItDown,
    ocr_service: LLMVisionOCRService,
    ocr_limits: OCRLimits,
    *,
    priority: float = -2.0,
) -> None:
    """Register Mermaid-safe Office OCR converters ahead of markitdown-ocr (-1.0)."""
    md.register_converter(
        MermaidSafePptxConverter(ocr_service=ocr_service, ocr_limits=ocr_limits),
        priority=priority,
    )
    md.register_converter(
        MermaidSafeDocxConverter(ocr_service=ocr_service, ocr_limits=ocr_limits),
        priority=priority,
    )
    md.register_converter(
        MermaidSafeXlsxConverter(ocr_service=ocr_service, ocr_limits=ocr_limits),
        priority=priority,
    )


def build_markitdown(cfg: Settings) -> tuple[MarkItDown, bool, str]:
    """Initialize MarkItDown with optional markitdown-ocr + OpenAI-compatible client."""
    ocr_active = False
    ocr_status = "disabled"
    llm_client: OpenAI | None = None
    ocr_limits = OCRLimits(
        max_image_pixels=cfg.ocr_max_image_pixels,
        max_image_bytes=cfg.ocr_max_image_bytes,
    )

    if cfg.ocr_enabled:
        if not cfg.llm_model:
            ocr_status = "disabled_missing_llm_model"
            logger.warning("OCR_ENABLED=true but LLM_MODEL is not set; starting without LLM OCR.")
        elif not cfg.llm_api_key and (
            not cfg.llm_base_url or "api.openai.com" in cfg.llm_base_url.lower()
        ):
            ocr_status = "disabled_missing_llm_api_key"
            logger.warning(
                "OCR_ENABLED=true but LLM_API_KEY is not set for OpenAI endpoint; "
                "starting without LLM OCR."
            )
        else:
            effective_key = cfg.llm_api_key or "not-needed"
            if not cfg.llm_ssl_verify:
                logger.warning("LLM_SSL_VERIFY=false: TLS certificate verification is disabled.")
            http_client = httpx.Client(
                verify=cfg.llm_ssl_verify,
                timeout=cfg.llm_timeout,
                event_hooks={
                    "request": [log_llm_request],
                    "response": [log_llm_response],
                },
            )
            client_kwargs: dict[str, Any] = {
                "api_key": effective_key,
                "timeout": cfg.llm_timeout,
                "max_retries": cfg.llm_max_retries,
                "http_client": http_client,
            }
            if cfg.llm_base_url:
                client_kwargs["base_url"] = cfg.llm_base_url

            llm_client = OpenAI(**client_kwargs)
            ocr_active = True
            ocr_status = "enabled"
            logger.info(
                "MarkItDown OCR enabled: model=%s base_url=%s ssl_verify=%s",
                cfg.llm_model,
                cfg.llm_base_url or "https://api.openai.com/v1 (default)",
                cfg.llm_ssl_verify,
            )
    else:
        logger.info("OCR_ENABLED=false: running MarkItDown in text-only mode.")

    if not cfg.api_key:
        logger.warning(
            "EXTERNAL_LOADER_API_KEY is empty: /process is unauthenticated. "
            "Set a key before exposing this service or connecting Open WebUI "
            "(Open WebUI skips external extraction if no API key is configured)."
        )

    kwargs: dict[str, Any] = {
        "enable_builtins": True,
        "enable_plugins": ocr_active,
    }
    if ocr_active and llm_client is not None:
        kwargs["llm_client"] = llm_client
        kwargs["llm_model"] = cfg.llm_model
        kwargs["llm_prompt"] = cfg.llm_ocr_prompt
        kwargs["ocr_limits"] = ocr_limits

    md = MarkItDown(**kwargs)

    if ocr_active and llm_client is not None and cfg.llm_model:
        ocr_service = LLMVisionOCRService(
            client=llm_client,
            model=cfg.llm_model,
            default_prompt=cfg.llm_ocr_prompt,
            ocr_limits=ocr_limits,
        )
        register_mermaid_safe_converters(md, ocr_service, ocr_limits)
        logger.info("Mermaid-safe Office OCR converters registered (PPTX, DOCX, XLSX).")

    return md, ocr_active, ocr_status

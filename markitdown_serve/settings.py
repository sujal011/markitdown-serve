"""Environment-based configuration for markitdown-serve."""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_OCR_PROMPT = (
    "Transcribe all visible text accurately, preserving layout and Markdown tables. "
    "For simple diagrams (flowcharts, process steps, org charts, sequence or architecture "
    "diagrams, mind maps), represent them as a valid fenced Mermaid code block "
    "(```mermaid ... ```) and quote node labels containing special characters or parentheses. "
    "For charts with numeric data, extract a Markdown table and a brief summary. "
    "For photos with little text, add a concise factual description. "
    "Return only the extracted content with no commentary."
)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, *, min_value: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be an integer, got {raw!r}") from exc
    if value < min_value:
        raise ValueError(f"Environment variable {name} must be >= {min_value}, got {value}")
    return value


def _env_float(name: str, default: float, *, min_value: float = 0.0) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be a number, got {raw!r}") from exc
    if value < min_value:
        raise ValueError(f"Environment variable {name} must be >= {min_value}, got {value}")
    return value


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    host: str = "0.0.0.0"
    port: int = 8083
    api_key: str = ""
    ocr_enabled: bool = True
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    llm_ocr_prompt: str = DEFAULT_OCR_PROMPT
    llm_timeout: float = 120.0
    llm_max_retries: int = 2
    llm_ssl_verify: bool = True
    max_file_size_bytes: int = 50 * 1024 * 1024
    ocr_max_image_pixels: int = 40_000_000
    ocr_max_image_bytes: int = 20 * 1024 * 1024
    log_level: str = "INFO"
    log_health_checks: bool = False

    @classmethod
    def from_env(cls) -> Settings:
        base_url = (os.getenv("LLM_BASE_URL") or "").strip() or None
        api_key = (os.getenv("LLM_API_KEY") or "").strip() or None
        model = (os.getenv("LLM_MODEL") or "").strip() or None
        prompt = (os.getenv("LLM_OCR_PROMPT") or "").strip() or DEFAULT_OCR_PROMPT
        max_mb = _env_int("MAX_FILE_SIZE_MB", 50, min_value=1)
        return cls(
            host=(os.getenv("HOST") or "0.0.0.0").strip(),
            port=_env_int("PORT", 8083, min_value=1),
            api_key=(os.getenv("EXTERNAL_LOADER_API_KEY") or "").strip(),
            ocr_enabled=_env_bool("OCR_ENABLED", True),
            llm_base_url=base_url,
            llm_api_key=api_key,
            llm_model=model,
            llm_ocr_prompt=prompt,
            llm_timeout=_env_float("LLM_TIMEOUT", 120.0, min_value=1.0),
            llm_max_retries=_env_int("LLM_MAX_RETRIES", 2, min_value=0),
            llm_ssl_verify=_env_bool("LLM_SSL_VERIFY", True),
            max_file_size_bytes=max_mb * 1024 * 1024,
            ocr_max_image_pixels=_env_int("OCR_MAX_IMAGE_PIXELS", 40_000_000, min_value=1),
            ocr_max_image_bytes=_env_int("OCR_MAX_IMAGE_BYTES", 20 * 1024 * 1024, min_value=1),
            log_level=(os.getenv("LOG_LEVEL") or "INFO").strip().upper(),
            log_health_checks=_env_bool("LOG_HEALTH_CHECKS", False),
        )

# markitdown-serve

[![CI](https://github.com/sujal011/markitdown-serve/actions/workflows/ci.yml/badge.svg)](https://github.com/sujal011/markitdown-serve/actions/workflows/ci.yml)
[![Publish Docker Image](https://github.com/sujal011/markitdown-serve/actions/workflows/docker-publish.yml/badge.svg)](https://github.com/sujal011/markitdown-serve/actions/workflows/docker-publish.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

FastAPI HTTP server wrapping Microsoft's [`markitdown`](https://github.com/microsoft/markitdown) and [`markitdown-ocr[llm]`](https://pypi.org/project/markitdown-ocr/) to expose an **[Open WebUI External Extraction API](https://docs.openwebui.com/features/knowledge/external-extraction)**-compatible endpoint — with OpenAI-compatible Vision LLM OCR, Mermaid diagram extraction, and structured request logging.

## Features

- **Drop-in Open WebUI adapter**: Implements `PUT /process` with raw bytes, Bearer token auth, `X-Filename` / `X-Original-Name`, and forwarded user headers.
- **Full format support**: Packages `markitdown[all]` (PDF, DOCX, PPTX, XLSX, HTML, CSV, JSON, EPUB, Outlook MSG, ZIP, audio/video metadata via `ffmpeg` and `exiftool`, and more).
- **OpenAI-compatible Vision OCR**: Works with OpenAI, LiteLLM, vLLM, Ollama, or any OpenAI-compatible `/chat/completions` endpoint.
- **Mermaid diagram preservation**: Extracts simple diagrams as fenced ```` ```mermaid ```` blocks and preserves them intact across **PDF, PNG/JPG, PPTX, DOCX, and XLSX**.
- **Structured logging**: Correlates `REQ`, `PROCESS`, outgoing LLM OCR requests/responses, and `RES` lines via `X-Request-ID` — without logging secrets, tokens, or base64 image payloads.
- **Production-ready container**: Multi-arch (`linux/amd64`, `linux/arm64`), non-root user, reproducible `uv.lock`, and built-in Docker `HEALTHCHECK`.
- **Full and slim images**: The default image retains all MarkItDown formats; the slim image keeps PDF, Office, image, and OCR support while omitting optional audio/video and cloud document-intelligence integrations.

## Quick Start

### `docker run`

```bash
docker run -d --name markitdown-serve -p 8083:8083 \
  -e EXTERNAL_LOADER_API_KEY="change-me-to-a-strong-random-key" \
  -e OCR_ENABLED=true \
  -e LLM_BASE_URL="https://api.openai.com/v1" \
  -e LLM_API_KEY="sk-..." \
  -e LLM_MODEL="gpt-4o" \
  ghcr.io/sujal011/markitdown-serve:latest
```

### `docker compose`

```bash
cp .env.example .env
# Edit .env with EXTERNAL_LOADER_API_KEY, LLM_BASE_URL, LLM_API_KEY, LLM_MODEL
docker compose up -d
docker compose logs -f
```

To build locally instead of pulling a prebuilt image:

```bash
docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build
```

## Published Images

- **GitHub Container Registry (GHCR)**: `ghcr.io/sujal011/markitdown-serve`
- **Docker Hub**: `docker.io/sujal011/markitdown-serve` 

Tags:
- `:latest` and `:sha-<short>` on pushes to `main`
- `:X.Y.Z`, `:X.Y`, `:X` on semver Git tags (`vX.Y.Z`)
- `:slim-latest` and `:slim-sha-<short>` for the slim Office/OCR image
- `:X.Y.Z-slim`, `:X.Y-slim`, `:X-slim` on semver Git tags

The slim image retains PDF, DOCX, PPTX, XLS, XLSX, and Outlook MSG conversion, plus the existing OCR workflows. It omits optional audio/video, YouTube-transcription, and Azure document-intelligence integrations. For a local slim build, run:

```bash
docker build -f Containerfile --build-arg INSTALL_FULL_EXTRAS=false -t markitdown-serve:slim .
```

## Open WebUI Setup

In **Admin Panel → Settings → Documents** (or via Open WebUI environment variables):

| Setting | Environment variable | Value |
| --- | --- | --- |
| Content Extraction Engine | `CONTENT_EXTRACTION_ENGINE` | `external` |
| External Document Loader URL | `EXTERNAL_DOCUMENT_LOADER_URL` | `http://host.docker.internal:8083` (separate compose) or `http://markitdown-serve:8083` (shared network) |
| External Document Loader API Key | `EXTERNAL_DOCUMENT_LOADER_API_KEY` | Same value as `EXTERNAL_LOADER_API_KEY` |

> **Important:** Open WebUI requires `EXTERNAL_DOCUMENT_LOADER_API_KEY` to be non-empty; otherwise it silently falls back to its built-in loaders and never calls `/process`.

Optional custom header (`EXTERNAL_DOCUMENT_LOADER_HEADERS`) to guarantee original filename forwarding:

```json
{
  "X-Original-Name": "{{FILE_NAME}}"
}
```

## API Reference

| Method | Path | Description |
| --- | --- | --- |
| `PUT` | `/process` | Accepts raw unmodified file bytes, returns `{ "page_content": "...", "metadata": { ... } }` |
| `GET` | `/health` | Service health, `markitdown` version, and active OCR status (never exposes secrets) |
| `GET` | `/` | Lightweight service metadata |

Example request:

```bash
curl -X PUT http://localhost:8083/process \
  -H "Authorization: Bearer change-me-to-a-strong-random-key" \
  -H "Content-Type: application/pdf" \
  -H "X-Filename: sample.pdf" \
  --data-binary @sample.pdf
```

Status codes from `PUT /process`:
- `200` — converted successfully
- `400` — empty request body
- `401` — missing or invalid Bearer token (when `EXTERNAL_LOADER_API_KEY` is set)
- `413` — upload exceeds `MAX_FILE_SIZE_MB` or OCR resource limit
- `415` — unsupported file format
- `422` — file conversion error
- `500` — unexpected internal error

## Configuration Reference

| Variable | Default | Description |
| --- | --- | --- |
| `HOST` | `0.0.0.0` | Bind host for CLI execution |
| `PORT` | `8083` | Container listening port |
| `MARKITDOWN_PORT` | `8083` | Host port mapped in `docker-compose.yml` |
| `MARKITDOWN_SERVE_TAG` | `latest` | Image tag used in `docker-compose.yml` |
| `EXTERNAL_LOADER_API_KEY` | *(empty)* | Bearer token required on `PUT /process` |
| `MAX_FILE_SIZE_MB` | `50` | Maximum allowed upload size in MB |
| `OCR_ENABLED` | `true` | Enable LLM Vision OCR and image captioning |
| `LLM_BASE_URL` | *(OpenAI default)* | Base URL of OpenAI-compatible API |
| `LLM_API_KEY` | *(empty)* | API key for the LLM endpoint (optional for local unauthenticated servers) |
| `LLM_MODEL` | *(empty)* | Vision-capable model name or alias |
| `LLM_OCR_PROMPT` | *(built-in Mermaid + OCR prompt)* | Custom prompt sent to the Vision LLM |
| `LLM_TIMEOUT` | `120` | Request timeout in seconds for LLM OCR calls |
| `LLM_MAX_RETRIES` | `2` | SDK retry count for failed LLM OCR calls |
| `LLM_SSL_VERIFY` | `true` | Set `false` only for self-signed TLS gateways |
| `OCR_MAX_IMAGE_PIXELS` | `40000000` | Per-image pixel limit enforced by `markitdown-ocr` |
| `OCR_MAX_IMAGE_BYTES` | `20971520` | Per-image byte limit (20 MB) enforced by `markitdown-ocr` |
| `LOG_LEVEL` | `INFO` | Python logging level |
| `LOG_HEALTH_CHECKS` | `false` | Log `GET /health` requests when `true` |

## OCR & Mermaid Behavior by File Type

| Format | Pipeline | Mermaid fence handling |
| --- | --- | --- |
| **PDF** | `markitdown-ocr` (`PdfConverterWithOCR`) | Appended as raw Markdown — intact |
| **PNG / JPG / JPEG** | Built-in `ImageConverter` + `exiftool` | Appended as raw Markdown — intact |
| **PPTX** | `MermaidSafePptxConverter` (priority `-2.0`) | Skips single-line `llm_caption()` alt text (which strips `\n`, `[`, `]`) and protects fenced blocks |
| **DOCX** | `MermaidSafeDocxConverter` (priority `-2.0`) | Protects fenced blocks from `html.escape()` / `markdownify` escaping and italics wrapping |
| **XLSX** | `MermaidSafeXlsxConverter` (priority `-2.0`) | Same fenced-block protection under `### Images in this sheet:` |

## Logging & Troubleshooting

Example log flow for a single `PUT /process` call:

```text
INFO [markitdown_serve] REQ id=fe832afccda0 PUT /process client=172.21.0.1 content_type=application/pdf ... auth=bearer file=scan.pdf user=alice@example.com role=-
INFO [markitdown_serve] PROCESS id=fe832afccda0 start file=scan.pdf mimetype=application/pdf ext=.pdf bytes=2643519 ocr=True user=alice@example.com
INFO [markitdown_serve.ocr_llm] LLM OCR request -> method=POST url=https://api.openai.com/v1/chat/completions content_length=43985
INFO [markitdown_serve.ocr_llm] LLM OCR response <- method=POST url=https://api.openai.com/v1/chat/completions status=200 duration_ms=2450.2
INFO [markitdown_serve] PROCESS id=fe832afccda0 done file=scan.pdf mimetype=application/pdf bytes=2643519 chars=148 title=None ocr=True duration_ms=2612.8 user=alice@example.com
INFO [markitdown_serve] RES id=fe832afccda0 PUT /process status=200 duration_ms=2640.1 client=172.21.0.1 file=scan.pdf
```

- **Open WebUI never calls `/process`**: confirm `EXTERNAL_DOCUMENT_LOADER_API_KEY` is saved and non-empty in Open WebUI.
- **LLM OCR returns `404`**: verify whether your gateway expects `/v1` in `LLM_BASE_URL` (the OpenAI SDK appends `/chat/completions`).
- **OCR disabled in `/health`**: check `ocr_status` (`disabled_missing_llm_model`, `disabled_missing_llm_api_key`, or `disabled`).

## Local Development

```bash
uv sync --extra dev --extra full
uv run ruff check markitdown_serve tests
uv run ruff format --check markitdown_serve tests
uv run mypy markitdown_serve
uv run pytest -v
```

## License & Attribution

MIT License — see [LICENSE](LICENSE). Built on top of [`microsoft/markitdown`](https://github.com/microsoft/markitdown) and [`markitdown-ocr`](https://pypi.org/project/markitdown-ocr/).

"""CLI entrypoint for running markitdown-serve."""

from __future__ import annotations

import uvicorn

from .settings import Settings


def main() -> None:
    cfg = Settings.from_env()
    uvicorn.run(
        "markitdown_serve.app:app",
        host=cfg.host,
        port=cfg.port,
        proxy_headers=True,
        forwarded_allow_ips="*",
    )


if __name__ == "__main__":
    main()

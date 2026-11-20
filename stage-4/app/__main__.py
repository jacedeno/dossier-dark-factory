"""Entry point: serve the application on 0.0.0.0:$PORT (default 8080)."""

from __future__ import annotations

import logging
import os

import uvicorn


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per provider request is noise
    port = int(os.environ.get("PORT") or "8080")
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=port,
        workers=1,
        backlog=1024,
        timeout_keep_alive=30,
        access_log=False,
    )


if __name__ == "__main__":
    main()

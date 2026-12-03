"""Run the API on its own.

The desktop shell starts this as a sidecar, so it has to be a single
executable that binds a port and stays up until it is stopped.
"""

from __future__ import annotations

import logging
import os

import uvicorn

from app.core.config import settings

logger = logging.getLogger(__name__)


def main() -> None:
    """Start the API server."""
    logging.basicConfig(
        level=logging.DEBUG if settings.debug else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    # The desktop shell passes the port it wants the backend on.
    port = int(os.environ.get("SOCRATA_PORT", settings.server_port))
    host = os.environ.get("SOCRATA_HOST", settings.server_host)

    logger.info("starting Socrata on http://%s:%s", host, port)

    # The app object is passed directly rather than by name, because a
    # frozen build cannot import it by string.
    from app.main import app

    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level="debug" if settings.debug else "info",
    )


if __name__ == "__main__":
    main()

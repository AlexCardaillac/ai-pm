"""Production entry point: `python -m app.serve` (the prod image's command).

Uvicorn with the app's own logging (JSON lines in production) and no proxy handling of its
own: `create_app` trusts X-Forwarded-For only from `TRUSTED_PROXIES`.
"""

import uvicorn

from app.config import get_settings
from app.core.logs import configure_logging

# Open chat streams get this long to finish when the container stops.
GRACEFUL_SHUTDOWN_SECONDS = 10


def main() -> None:
    settings = get_settings()  # refuses to start in production without the secrets
    configure_logging(json_lines=settings.json_logs)
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",  # inside the container: only Caddy and the worker can reach it
        port=8000,
        proxy_headers=False,
        server_header=False,
        access_log=False,
        log_config=None,
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_SECONDS,
    )


if __name__ == "__main__":
    main()

"""Write a production .env with fresh secrets: `just prod-env <file>` or `just prod-up`.

    python scripts/prod_env.py --out .env.server      the server's .env: generated secrets, and
                                                      blanks for what only you can supply
    python scripts/prod_env.py --smoke --out .env.smoke
                                                      throwaway values for the local smoke
                                                      test (`just prod-up`), never real keys

Refuses to overwrite an existing file. Both names match `.env.*`, which git ignores and the
pre-commit hook blocks.
"""

import argparse
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from cryptography.fernet import Fernet
from gen_vapid import vapid_pair

from app.auth import hash_password

SMOKE_PORT = 8080


def render(*, smoke: bool) -> str:
    vapid_public, vapid_private = vapid_pair()
    db_password = secrets.token_hex(24)  # hex: safe inside DATABASE_URL
    if smoke:
        password = secrets.token_urlsafe(12)
        owner = {
            "OWNER_NAME": "Smoke Test",
            "APP_PASSWORD_HASH": hash_password(password),
            "SMOKE_PASSWORD": password,
            "APP_ORIGINS": f"http://localhost:{SMOKE_PORT}",
            # Never called by the smoke test; production only checks they are set.
            "GEMINI_API_KEY": "smoke-test-not-a-key",
            "VAPID_SUBJECT": "mailto:smoke@example.invalid",
            "GOOGLE_CLIENT_ID": "smoke-test.apps.googleusercontent.com",
            "GOOGLE_CLIENT_SECRET": "smoke-test-not-a-secret",
            "AIPM_TAG": "local",
            "AIPM_ENV_FILE": ".env.smoke",
            "AIPM_HTTP_PORT": str(SMOKE_PORT),
        }
    else:
        owner = {
            "OWNER_NAME": "",
            "APP_PASSWORD_HASH": "",
            "APP_ORIGINS": "https://aipm.<tailnet>.ts.net",
            "GEMINI_API_KEY": "",
            "VAPID_SUBJECT": "mailto:<you@example.com>",
            "GOOGLE_CLIENT_ID": "",
            "GOOGLE_CLIENT_SECRET": "",
        }
    values = {
        # Lets plain `docker compose ...` in /opt/ai-pm find the production file.
        "COMPOSE_FILE": "docker-compose.prod.yml",
        "TIMEZONE": "Australia/Sydney",
        "FEATURES": "tasks,chat,push,google,briefing",
        "POSTGRES_USER": "aipm",
        "POSTGRES_PASSWORD": db_password,
        "POSTGRES_DB": "aipm",
        "SESSION_SECRET": secrets.token_urlsafe(48),
        "MCP_TOKEN": secrets.token_urlsafe(32),
        "TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode("ascii"),
        "VAPID_PUBLIC_KEY": vapid_public,
        "VAPID_PRIVATE_KEY": vapid_private,
        **owner,
    }
    header = (
        "# Throwaway values for `just prod-up`. Delete with `just prod-down`.\n"
        if smoke
        else "# Production .env for the server (docs/RUNBOOK.md). Fill in the blanks and the\n"
        "# <...> values, keep a copy in your password manager, then `chmod 600 .env` on the\n"
        "# server.\n"
        "# APP_PASSWORD_HASH: `just hash-password`. The rest are documented in .env.example.\n"
    )
    # Single quotes: argon2 hashes contain `$`, which compose would otherwise expand.
    return header + "".join(f"{key}='{value}'\n" for key, value in values.items())


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Write a production .env with fresh secrets.")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--if-missing", action="store_true", help="do nothing if --out exists")
    args = parser.parse_args(argv)
    out: Path = args.out
    if out.exists():
        if args.if_missing:
            return 0
        print(f"{out} exists; not overwriting it.", file=sys.stderr)
        return 1
    out.write_text(render(smoke=args.smoke), encoding="utf-8", newline="\n")
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

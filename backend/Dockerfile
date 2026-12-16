# Backend image, shared by the api, worker and migrate services.
# Targets: `dev` (dev dependencies, source bind-mounted, --reload) and `prod` (source baked in).

# Base images from AWS's mirror of the Docker official images (same tags): no Docker Hub
# rate limits, which have failed CI's anonymous pulls.
FROM public.ecr.aws/docker/library/python:3.14-slim-trixie AS base
COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /uvx /bin/
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-install-project --no-dev

FROM base AS dev
RUN uv sync --locked --no-install-project
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

FROM base AS prod
# The release tag (v1.2.3), set by CI: /api/health reports it, and deploys check it.
ARG APP_VERSION=
ENV PYTHONDONTWRITEBYTECODE=1 \
    APP_VERSION=${APP_VERSION}
RUN useradd --system --uid 10001 --no-create-home app
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
USER app
EXPOSE 8000
# Uvicorn with JSON logs; X-Forwarded-For is trusted only from TRUSTED_PROXIES (app.serve).
CMD ["python", "-m", "app.serve"]

# Production web image: the built PWA, served by Caddy, which also proxies /api to the api
# service (docker-compose.prod.yml). The dev server has its own image (Dockerfile.dev).

# Base images from AWS's mirror of the Docker official images (same tags): no Docker Hub
# rate limits, which have failed CI's anonymous pulls.

# The build output is static files, so build on the host's platform even for an arm64 image.
FROM --platform=$BUILDPLATFORM public.ecr.aws/docker/library/node:26-trixie-slim AS build
RUN npm install -g pnpm@12.25.1
WORKDIR /app
COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY . .
# The release tag (v1.2.3), set by CI; Settings shows it.
ARG APP_VERSION=
# Type-checking runs in CI (it also reads backend test cases, outside this build context).
RUN pnpm exec vite build

FROM public.ecr.aws/docker/library/caddy:2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=6 \
    CMD wget -q -O /dev/null http://127.0.0.1:8080/api/health || exit 1

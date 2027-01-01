# syntax=docker/dockerfile:1
#
# Lodestone — single image, one process, one port.
#
# Node only builds the frontend; runtime carries the Python API plus
# frontend/dist (serve.py already hosts it). The repo layout inside the image
# is the same as on disk — radar_pkg/core.py resolves DATA from its own path.
#
# Crawl in the container needs the `gh` CLI (it is how GitHub auth works).
# Auth is passed through GH_TOKEN; the skill install endpoints are disabled
# by default outside loopback unless RADAR_TOKEN is set (see README Security).

FROM node:22-bookworm-slim AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build


FROM python:3.13-slim AS runtime
ARG GH_VERSION=2.108.0
ARG TARGETARCH=amd64
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    RADAR_HOST=0.0.0.0 \
    LODESTONE_HOME=/data/lodestone

RUN apt-get update \
 && apt-get install -y --no-install-recommends git curl ca-certificates \
 && curl -fsSL "https://github.com/cli/cli/releases/download/v${GH_VERSION}/gh_${GH_VERSION}_linux_${TARGETARCH}.tar.gz" \
    | tar -xz -C /tmp \
 && install /tmp/gh_${GH_VERSION}_linux_${TARGETARCH}/bin/gh /usr/local/bin/gh \
 && rm -rf /tmp/gh_* \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY radar.py env_loader.py config.toml ./
COPY radar_pkg/ radar_pkg/
COPY sources/ sources/
COPY scrapers/ scrapers/
COPY db/ db/
COPY data/awesome_lists_seed.json data/awesome_lists_seed.json
COPY SKILL.md LICENSE ./
COPY command/ command/
COPY scripts/healthcheck.py scripts/healthcheck.py
COPY --from=frontend /src/frontend/dist frontend/dist

RUN useradd --uid 10001 --create-home --home-dir /home/lodestone lodestone \
 && mkdir -p /data/lodestone /app/data \
 && chown -R lodestone:lodestone /data /app/data

USER lodestone
VOLUME ["/data"]
EXPOSE 8765

# /api/health is the same probe the docs and SKILL.md point at. A non-loopback
# bind needs the bearer token, and the script sends $RADAR_TOKEN when set.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python3", "scripts/healthcheck.py"]

# serve.py refuses a non-loopback bind without RADAR_TOKEN — compose passes it.
CMD ["python3", "radar.py", "serve", "8765"]

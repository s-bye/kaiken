# One image for the API, the bot worker and the admin CLI (D-031). Targets:
#   dev      — + test dependencies; compose.yaml mounts api/ over /app for live reload
#   runtime  — the default; what deploy/docker/compose.yaml runs on a server
FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY api/requirements.txt ./
RUN pip install -r requirements.txt \
 && useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin tracker

FROM base AS dev
COPY api/requirements-dev.txt ./
RUN pip install -r requirements-dev.txt
COPY api/ ./
USER tracker
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

FROM base AS runtime
COPY api/app ./app
COPY api/migrations ./migrations
COPY api/static ./static
USER tracker
EXPOSE 8000
# Only Caddy reaches the API on the compose network, so the forwarded client address is trusted from any peer (D-009).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", \
     "--proxy-headers", "--forwarded-allow-ips", "*", "--no-server-header"]

# syntax=docker/dockerfile:1.7
# IB Status API (FastAPI). Build context: repository root.

FROM python:3.12.16-slim-trixie AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY app/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app/pyproject.toml ./
COPY app/src ./src
RUN pip install --no-cache-dir --no-deps ./

FROM python:3.12.16-slim-trixie AS runtime
LABEL org.opencontainers.image.title="ib-status-api" \
      org.opencontainers.image.description="IB Status REST API and Prometheus metrics" \
      org.opencontainers.image.source="https://github.com/israelb014/ib-status" \
      org.opencontainers.image.licenses="MIT"
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
COPY --from=builder /opt/venv /opt/venv
WORKDIR /app
# Alembic migrations ship in the API image; the migration Job reuses it.
COPY app/alembic.ini ./
COPY app/migrations ./migrations
COPY config/targets.yaml /config/targets.yaml
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-m", "ibstatus.healthcheck", "api"]
CMD ["uvicorn", "ibstatus.api:app_factory", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", "--no-access-log"]

# syntax=docker/dockerfile:1.7
# IB Status checker worker. Build context: repository root.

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
LABEL org.opencontainers.image.title="ib-status-worker" \
      org.opencontainers.image.description="IB Status uptime checker" \
      org.opencontainers.image.source="https://github.com/israelb014/ib-status" \
      org.opencontainers.image.licenses="MIT"
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
COPY --from=builder /opt/venv /opt/venv
COPY config/targets.yaml /config/targets.yaml
WORKDIR /app
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HEARTBEAT_FILE=/tmp/worker-heartbeat
USER 10001:10001
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD ["python", "-m", "ibstatus.healthcheck", "worker"]
CMD ["python", "-m", "ibstatus.worker"]

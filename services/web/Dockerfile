# syntax=docker/dockerfile:1.7
# IB Status dashboard (static, nginx). Build context: repository root.

FROM alpine:3.23 AS assets
WORKDIR /site
COPY web/index.html ./
# Pre-compress so nginx can serve .gz without spending CPU per request.
RUN gzip -9 -k index.html

FROM nginxinc/nginx-unprivileged:1.31.2-alpine3.23 AS runtime
LABEL org.opencontainers.image.title="ib-status-web" \
      org.opencontainers.image.description="IB Status dashboard" \
      org.opencontainers.image.source="https://github.com/israelb014/ib-status" \
      org.opencontainers.image.licenses="MIT"
# Pull in Alpine security fixes released after the base image was built.
USER root
RUN apk upgrade --no-cache
COPY web/nginx.conf /etc/nginx/conf.d/default.conf
COPY web/gzip.conf /etc/nginx/conf.d/gzip.conf
COPY --from=assets /site/ /usr/share/nginx/html/
USER 101:101
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/nginx-health"]

# syntax=docker/dockerfile:1
# Only what the prices need. The import runs on a Mac, from a copy of the repository.
FROM --platform=$BUILDPLATFORM python:3.14-alpine@sha256:9d944bbbe74e157fd2489f44c5217fdf29c5edde90a11f1a99626570ae0ce193 AS build
COPY kortopia_sync /app/kortopia_sync
RUN python -m compileall -q /app && mkdir /data

# Nothing is run in this part, so one machine can build it for both platforms.
FROM python:3.14-alpine@sha256:9d944bbbe74e157fd2489f44c5217fdf29c5edde90a11f1a99626570ae0ce193
LABEL org.opencontainers.image.source="https://github.com/frankbille/kortopia-sync" \
      org.opencontainers.image.description="Fills the Kortopia server with prices, once a day"
COPY --from=build /app /app
COPY --from=build --chown=10001:10001 /data /data
COPY container/kortopia-sync container/wait /usr/local/bin/
ARG VERSION=dev
ENV KORTOPIA_FOLDER=/data KORTOPIA_VERSION=$VERSION PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
VOLUME /data
# Unhealthy when no new prices have been delivered for some days. Coolify shows it, but tells nobody: that is what the second scheduled task is for.
HEALTHCHECK --interval=30m --timeout=20s --start-period=1m --start-interval=10s --retries=1 CMD ["kortopia-sync", "health"]
CMD ["wait"]

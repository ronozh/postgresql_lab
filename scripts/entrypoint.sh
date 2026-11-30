#!/bin/sh
# Container start: bring the schema up to date, then start the API.
#
# Fine for a single container. With several replicas, every one would race
# to migrate on start; in production, run `alembic upgrade head` once as a
# separate job before rolling out the app.

# Stop at the first failing command: never start the API on a schema that
# failed to migrate.
set -e

alembic upgrade head

# exec replaces this shell with uvicorn, so uvicorn becomes PID 1 and gets
# Docker's SIGTERM directly, which lets it shut down gracefully on
# `docker compose stop`.
# --timeout-graceful-shutdown: on shutdown uvicorn waits for open connections
# before it runs the app's shutdown, and a live-status stream stays open
# until its job ends. After 5 s it cancels them (Docker kills at 10 s);
# browsers reconnect to another worker and re-read the job.
# Worker count comes from $WEB_CONCURRENCY (docker-compose.yml).
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --timeout-graceful-shutdown 5

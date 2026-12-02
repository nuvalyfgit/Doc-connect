# syntax=docker/dockerfile:1

# ---------------------------------------------------------------- base
# 3.11 everywhere: the Dockerfile, CI and docs/design/05-tech-stack.md agree (task P1-02).
# so pick one and make both agree).
FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # Everything the database needs lives in db/ (see db/README.md), including
    # alembic.ini -- so a bare `alembic upgrade head` would not find its config.
    # Alembic's CLI reads ALEMBIC_CONFIG as the default for `-c`, which keeps every
    # call site working unchanged: compose commands, the npm scripts, a shell in the
    # container. The two workflows that run Alembic on the GitHub runner instead of in
    # this image set the same variable themselves.
    ALEMBIC_CONFIG=db/alembic.ini

WORKDIR /app

# curl is used by the compose healthcheck.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
# requirements.txt currently starts with a UTF-8 BOM, which some pip versions choke on.
# Stripped here so the image builds today; task P1-03 removes it from the repo properly.
RUN sed -i '1s/^\xEF\xBB\xBF//' requirements.txt \
    && pip install -r requirements.txt

# Non-root. uploads/ is a mount point for the documents volume (and the thing that
# task P0-12 replaces with S3, because on Render this directory is ephemeral).
RUN useradd --create-home --uid 10001 app \
    && mkdir -p /app/uploads \
    && chown -R app:app /app

EXPOSE 8000

# ---------------------------------------------------------------- dev
FROM base AS dev

# Linters and type checker, so `ruff`/`mypy` behave in the container exactly as they do
# in CI. Deliberately not in the prod stage.
COPY requirements-dev.txt ./
RUN pip install -r requirements-dev.txt

# Source is bind-mounted by docker-compose, so nothing is COPYed here: edits on the
# host reload instantly.
USER app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

# ---------------------------------------------------------------- prod
FROM base AS prod

COPY --chown=app:app . .

USER app
# Single worker on purpose: app.main's lifespan starts the outbox and reminder loops
# in-process, so more than one worker double-delivers. Task P1-13 moves them to arq
# workers; raise --workers only after that lands.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]

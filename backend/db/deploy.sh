#!/bin/sh
# Everything the database needs, on every deploy. Run from backend/ (the image's /app).
#
#   sh db/deploy.sh
#
# This is what docker-compose.dokploy.yml runs before uvicorn, and what the dev stack
# runs too, so the two cannot drift. It is safe to run on every deploy and safe to run
# twice: migrations already applied are skipped, and the administrator is only created
# when the database has none.
#
# The exit codes are the whole design, because the caller chains this with
# `&& exec uvicorn`:
#
#   * `alembic upgrade head` MUST be allowed to fail. New code against a schema that did
#     not migrate is worse than no service, so a failed migration stops the API from
#     starting. Each migration runs in a transaction, so the schema is left on the
#     previous revision and redeploying the previous commit recovers.
#
#   * `--ensure` must NEVER fail, and does not. A bad bootstrap password means no
#     administrator is created and an error is logged; patients and doctors keep
#     working. Task P1-34 is the cautionary tale: a check that refused to boot over a
#     leftover environment variable turned a forgotten line into a 3am outage, because
#     Dokploy stops the old container before starting the new one and a reboot restarts
#     the only container there is. A broken bootstrap is meant to be caught by the gate
#     in .github/workflows/deploy.yml, which can fail safely, before anything deploys.
#
# `set -e` so the `&&` semantics above are not quietly lost if a line is added later.
set -e

echo "──▶ db/deploy.sh: migrating"
alembic upgrade head

echo "──▶ db/deploy.sh: schema is at"
alembic current

echo "──▶ db/deploy.sh: ensuring a platform administrator exists"
python -m app.create_admin --ensure

echo "──▶ db/deploy.sh: done"

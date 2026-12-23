#!/bin/sh
set -eu

if [ -n "${TWIGGY_DATABASE_URL_FILE:-}" ]; then
    if [ -n "${TWIGGY_DATABASE_URL:-}" ]; then
        echo "Configure only one database credential source." >&2
        exit 1
    fi
    TWIGGY_DATABASE_URL="$(cat "$TWIGGY_DATABASE_URL_FILE")"
    : "${TWIGGY_DATABASE_URL:?Database secret is empty}"
    export TWIGGY_DATABASE_URL
fi

if [ "${TWIGGY_ENV:-}" = production ] && [ "${RENDER:-}" = true ]; then
    : "${RENDER_EXTERNAL_HOSTNAME:?Missing Render hostname}"
    : "${RENDER_EXTERNAL_URL:?Missing Render URL}"
    export TWIGGY_ALLOWED_HOSTS="${TWIGGY_ALLOWED_HOSTS:-$RENDER_EXTERNAL_HOSTNAME,127.0.0.1:*}"
    export TWIGGY_ALLOWED_ORIGINS="${TWIGGY_ALLOWED_ORIGINS:-$RENDER_EXTERNAL_URL}"
    export TWIGGY_WEB_ORIGINS="${TWIGGY_WEB_ORIGINS:-$RENDER_EXTERNAL_URL}"
fi

if [ "${TWIGGY_BOOTSTRAP_CATALOGUE:-}" = 1 ]; then
    python -m backend.app bootstrap-catalogue
fi

exec uvicorn backend.app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --timeout-graceful-shutdown 10

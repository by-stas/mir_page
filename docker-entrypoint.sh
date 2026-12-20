#!/usr/bin/env sh
set -eu

if [ "$#" -gt 0 ]; then
    exec "$@"
fi

module="${APP_MODULE:-local_fastapi.server:app}"
host="${APP_HOST:-0.0.0.0}"
port="${APP_PORT:-8000}"
workers="${APP_WORKERS:-1}"

set -- python -m uvicorn "$module" --host "$host" --port "$port" --workers "$workers"

if [ -n "${SSL_CERT_FILE:-}" ] || [ -n "${SSL_KEY_FILE:-}" ]; then
    if [ -z "${SSL_CERT_FILE:-}" ] || [ -z "${SSL_KEY_FILE:-}" ]; then
        echo "SSL_CERT_FILE and SSL_KEY_FILE must be set together" >&2
        exit 1
    fi
    if [ ! -f "$SSL_CERT_FILE" ]; then
        echo "SSL certificate file not found: $SSL_CERT_FILE" >&2
        exit 1
    fi
    if [ ! -f "$SSL_KEY_FILE" ]; then
        echo "SSL key file not found: $SSL_KEY_FILE" >&2
        exit 1
    fi

    certfile="$SSL_CERT_FILE"
    if [ -n "${SSL_CHAIN_FILE:-}" ]; then
        if [ -f "$SSL_CHAIN_FILE" ]; then
            certfile="/tmp/uvicorn-fullchain.pem"
            cat "$SSL_CERT_FILE" "$SSL_CHAIN_FILE" > "$certfile"
        elif [ "${ALLOW_SELF_SIGNED_SSL:-}" != "true" ]; then
            echo "SSL chain file not found: $SSL_CHAIN_FILE" >&2
            exit 1
        fi
    fi

    set -- "$@" --ssl-certfile "$certfile" --ssl-keyfile "$SSL_KEY_FILE"
fi

exec "$@"

#!/bin/bash
# =============================================================================
# Jeseci Smart Learning Academy - API Service Launcher
# =============================================================================
# Author: Cavin Otieno
# License: MIT
#
# The public API surface is served by two cooperating processes:
#
#   1. The Jaclang walker engine serves the /walker/* contract that the
#      frontend client uses. It binds to the loopback interface only.
#   2. The FastAPI edge serves the REST surface, the health endpoint, the
#      CORS policy, and proxies /walker/* requests to the engine.
#
# Keeping a single public origin means the frontend needs one API base URL
# and the browser only ever makes cross-origin requests to one host.
#
# Environment variables:
#   PORT               Public port for the FastAPI edge   (default 8000)
#   JAC_API_PORT       Loopback port for the walker engine (default 8001)
#   JAC_API_BASE_URL   Walker engine URL used by the proxy (default derived)
# =============================================================================

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
PROJECT_ROOT="$(cd "${BACKEND_DIR}/.." && pwd)"

cd "${PROJECT_ROOT}"

export PYTHONPATH="${PROJECT_ROOT}:${BACKEND_DIR}:${PYTHONPATH:-}"
export PORT="${PORT:-8000}"
export JAC_API_PORT="${JAC_API_PORT:-8001}"
export JAC_API_BASE_URL="${JAC_API_BASE_URL:-http://127.0.0.1:${JAC_API_PORT}}"

JAC_PID=""
APP_PID=""

cleanup() {
    trap - EXIT INT TERM
    for pid in "${APP_PID}" "${JAC_PID}"; do
        if [ -n "${pid}" ] && kill -0 "${pid}" 2>/dev/null; then
            kill "${pid}" 2>/dev/null || true
        fi
    done
    wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# A Jaclang session file carries an anchor that no longer exists once the
# previous process is gone. Keeping it makes every walker spawn fail with
# "Invalid anchor id", so the session is rebuilt on start-up.
rm -f backend/app.session* backend/app.jir

# The walker engine compiles the Jaclang module during start-up, so the first
# requests are only served once the engine reports that it is ready.
jac serve backend/app.jac --port "${JAC_API_PORT}" &
JAC_PID=$!

echo "Waiting for the walker engine on port ${JAC_API_PORT}..."
for _ in $(seq 1 90); do
    if ! kill -0 "${JAC_PID}" 2>/dev/null; then
        echo "The walker engine exited during start-up." >&2
        exit 1
    fi

    if python3 - "${JAC_API_PORT}" <<'PYTHON_PROBE'
import socket
import sys

probe = socket.socket()
probe.settimeout(1)
try:
    probe.connect(("127.0.0.1", int(sys.argv[1])))
except OSError:
    sys.exit(1)
finally:
    probe.close()
PYTHON_PROBE
    then
        echo "The walker engine is ready."
        break
    fi

    sleep 1
done

uvicorn main:app --host 0.0.0.0 --port "${PORT}" --app-dir "${BACKEND_DIR}" &
APP_PID=$!

wait "${APP_PID}"

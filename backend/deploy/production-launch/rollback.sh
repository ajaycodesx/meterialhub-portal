#!/usr/bin/env bash
set -euo pipefail

TARGET_VERSION="${1:-}"

if [ -z "${TARGET_VERSION}" ]; then
    echo "Usage: $0 <target-image-tag>"
    echo "Example: $0 v1.2.3"
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPOSE_FILE="${SCRIPT_DIR}/../docker-compose.prod.yml"
SLACK_WEBHOOK_URL=${SLACK_WEBHOOK_URL:-""}
BASE_HEALTH_URL="http://localhost:8000/api/v1/health"

notify_slack() {
    local msg="$1"
    if [ -n "${SLACK_WEBHOOK_URL}" ]; then
        curl -s -X POST -H 'Content-type: application/json' \
            --data "{\"text\":\"${msg}\"}" \
            "${SLACK_WEBHOOK_URL}" > /dev/null || true
    fi
}

echo "Initiating emergency rollback to version: ${TARGET_VERSION}"

export MATERIALHUB_BACKEND_IMAGE="materialhub/backend:${TARGET_VERSION}"
export MATERIALHUB_BUYER_IMAGE="materialhub/buyer:${TARGET_VERSION}"
export MATERIALHUB_VENDOR_IMAGE="materialhub/vendor:${TARGET_VERSION}"
export MATERIALHUB_DRIVER_IMAGE="materialhub/driver:${TARGET_VERSION}"
export MATERIALHUB_ADMIN_IMAGE="materialhub/admin:${TARGET_VERSION}"

echo "Pulling container images for version ${TARGET_VERSION}"
docker compose -f "${COMPOSE_FILE}" pull backend buyer-panel vendor-panel driver-panel admin-panel || true

echo "Gracefully stopping active containers (30s timeout)"
docker compose -f "${COMPOSE_FILE}" stop --timeout 30 backend buyer-panel vendor-panel driver-panel admin-panel

echo "Starting rollback version containers"
docker compose -f "${COMPOSE_FILE}" up -d backend buyer-panel vendor-panel driver-panel admin-panel

echo "Verifying health status after rollback"
ROLLBACK_SUCCESS=false
for i in $(seq 1 15); do
    if docker compose -f "${COMPOSE_FILE}" exec -T backend curl -s -f "${BASE_HEALTH_URL}" > /dev/null; then
        ROLLBACK_SUCCESS=true
        break
    fi
    sleep 2
done

if [ "${ROLLBACK_SUCCESS}" = "true" ]; then
    echo "Rollback to version ${TARGET_VERSION} verified healthy"
    notify_slack "Rollback to v${TARGET_VERSION} completed on materialhub.in"
    exit 0
else
    echo "CRITICAL: Rollback version failed health check"
    notify_slack "EMERGENCY: Rollback to v${TARGET_VERSION} failed health check on materialhub.in"
    exit 1
fi

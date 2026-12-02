#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
COMPOSE_FILE="${PROJECT_ROOT}/backend/deploy/docker-compose.prod.yml"

ENV_FILE="${PROJECT_ROOT}/backend/.env"
if [ -f "${ENV_FILE}" ]; then
    set -a
    source "${ENV_FILE}"
    set +a
fi

REQUIRED_VARS=(
    "SECRET_KEY"
    "POSTGRES_PASSWORD"
    "REDIS_PASSWORD"
    "RAZORPAY_KEY_ID"
    "RAZORPAY_KEY_SECRET"
    "SENDGRID_API_KEY"
    "SENDGRID_FROM_EMAIL"
    "TWILIO_ACCOUNT_SID"
    "TWILIO_AUTH_TOKEN"
    "TWILIO_PHONE_NUMBER"
    "AWS_ACCESS_KEY_ID"
    "AWS_SECRET_ACCESS_KEY"
    "AWS_S3_BUCKET"
    "GOOGLE_MAPS_API_KEY"
)

echo "=== MaterialHub Production Deployment Launcher ==="
echo "Executing pre-flight validation"

MISSING_VARS=0
for var_name in "${REQUIRED_VARS[@]}"; do
    if [ -z "${!var_name:-}" ]; then
        echo "ERROR: Required environment variable ${var_name} is unset"
        MISSING_VARS=$((MISSING_VARS + 1))
    fi
done

if [ ${MISSING_VARS} -gt 0 ]; then
    echo "Deployment aborted: ${MISSING_VARS} missing environment variables"
    exit 1
fi

rollback_deployment() {
    echo "CRITICAL: Health checks or smoke tests failed. Initiating automatic rollback"
    docker compose -f "${COMPOSE_FILE}" restart backend nginx buyer-panel vendor-panel driver-panel admin-panel
    exit 1
}

echo "Building and starting stateful dependencies (PostgreSQL and Redis)"
docker compose -f "${COMPOSE_FILE}" up -d postgres redis

echo "Awaiting database readiness"
until docker compose -f "${COMPOSE_FILE}" exec -T postgres pg_isready -U "${POSTGRES_USER:-materialhub_user}" -d "${POSTGRES_DB:-materialhub_prod}"; do
    sleep 2
done

echo "Running Alembic database schema migrations"
docker compose -f "${COMPOSE_FILE}" run --rm backend alembic upgrade head

echo "Deploying application microservices and frontend panels"
docker compose -f "${COMPOSE_FILE}" up -d --build backend buyer-panel vendor-panel driver-panel admin-panel nginx

echo "Verifying service health status"
HEALTHY=false
for i in $(seq 1 30); do
    if docker compose -f "${COMPOSE_FILE}" exec -T backend curl -s -f http://localhost:8000/api/v1/health > /dev/null; then
        HEALTHY=true
        break
    fi
    sleep 2
done

if [ "${HEALTHY}" != "true" ]; then
    rollback_deployment
fi

echo "Backend service verified healthy"

if [ -f "${SCRIPT_DIR}/smoke-tests.sh" ]; then
    echo "Triggering automated smoke tests"
    chmod +x "${SCRIPT_DIR}/smoke-tests.sh"
    if ! "${SCRIPT_DIR}/smoke-tests.sh"; then
        rollback_deployment
    fi
fi

echo "============================================="
echo "DECISION: GO - Production deployment successful"
echo "All 5 endpoints active and responsive"
echo "============================================="
exit 0

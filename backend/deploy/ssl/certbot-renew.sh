#!/usr/bin/env bash
set -euo pipefail

DEPLOY_DIR="/opt/materialhub/deploy"
CERTBOT_DATA="/opt/materialhub/certbot"
WEBROOT="/var/www/certbot"
LOG_DIR="/var/log/materialhub"
LOG_FILE="${LOG_DIR}/certbot-renew.log"
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')

mkdir -p "${LOG_DIR}"

log() {
  echo "[${TIMESTAMP}] $*" >> "${LOG_FILE}"
}

log "Starting certificate renewal."

set +e
docker run --rm \
  -v "${CERTBOT_DATA}/conf:/etc/letsencrypt" \
  -v "${WEBROOT}:/var/www/certbot" \
  certbot/certbot renew \
    --webroot \
    -w /var/www/certbot \
    --quiet \
  >> "${LOG_FILE}" 2>&1
RENEWAL_EXIT=$?
set -e

if [[ "${RENEWAL_EXIT}" -eq 0 ]]; then
  log "Certificate renewal succeeded. Reloading nginx."
  docker compose -f "${DEPLOY_DIR}/docker-compose.prod.yml" exec -T nginx nginx -s reload >> "${LOG_FILE}" 2>&1
  log "Nginx reloaded successfully."
else
  log "Certificate renewal FAILED with exit code ${RENEWAL_EXIT}."
  if [[ -n "${SLACK_WEBHOOK_URL:-}" ]]; then
    curl -s -X POST "${SLACK_WEBHOOK_URL}" \
      -H 'Content-Type: application/json' \
      -d '{"text":"SSL renewal FAILED on materialhub.in"}'
  fi
  exit 1
fi

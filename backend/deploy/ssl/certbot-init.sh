#!/usr/bin/env bash
set -euo pipefail

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CERTBOT_DATA="/opt/materialhub/certbot"
WEBROOT="/var/www/certbot"
EMAIL="devops@materialhub.in"
DOMAINS=(
  "api.materialhub.in"
  "buyer.materialhub.in"
  "vendor.materialhub.in"
  "driver.materialhub.in"
  "admin.materialhub.in"
)

mkdir -p "${CERTBOT_DATA}/conf" "${CERTBOT_DATA}/www" "${DEPLOY_DIR}/ssl"

cert_valid() {
  local domain="$1"
  local cert_path="${CERTBOT_DATA}/conf/live/${domain}/fullchain.pem"
  if [[ ! -f "${cert_path}" ]]; then
    return 1
  fi
  local expiry
  expiry=$(openssl x509 -enddate -noout -in "${cert_path}" | cut -d= -f2)
  local expiry_epoch
  expiry_epoch=$(date -d "${expiry}" +%s 2>/dev/null || date -j -f "%b %d %T %Y %Z" "${expiry}" +%s)
  local now_epoch
  now_epoch=$(date +%s)
  local days_remaining=$(( (expiry_epoch - now_epoch) / 86400 ))
  [[ "${days_remaining}" -gt 30 ]]
}

for domain in "${DOMAINS[@]}"; do
  if cert_valid "${domain}"; then
    echo "Certificate for ${domain} is valid for more than 30 days. Skipping."
    continue
  fi

  echo "Obtaining certificate for ${domain}..."
  docker run --rm \
    -v "${CERTBOT_DATA}/conf:/etc/letsencrypt" \
    -v "${WEBROOT}:/var/www/certbot" \
    certbot/certbot certonly \
      --webroot \
      --webroot-path=/var/www/certbot \
      --email "${EMAIL}" \
      --agree-tos \
      --non-interactive \
      --domain "${domain}"
done

PRIMARY_DOMAIN="${DOMAINS[0]}"
LIVE_DIR="${CERTBOT_DATA}/conf/live/${PRIMARY_DOMAIN}"

if [[ -f "${LIVE_DIR}/fullchain.pem" ]]; then
  cp "${LIVE_DIR}/fullchain.pem" "${DEPLOY_DIR}/ssl/fullchain.pem"
  cp "${LIVE_DIR}/privkey.pem" "${DEPLOY_DIR}/ssl/privkey.pem"
  echo "Certificates copied to ${DEPLOY_DIR}/ssl/"
fi

docker compose -f "${DEPLOY_DIR}/docker-compose.prod.yml" exec nginx nginx -s reload
echo "Nginx reloaded."

#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_NAME="certbot-renew"
SYSTEMD_DIR="/etc/systemd/system"
LOG_DIR="/var/log/materialhub"
CRON_SCRIPT="/opt/materialhub/deploy/ssl/certbot-renew.sh"
CRON_LOG="${LOG_DIR}/certbot-renew.log"

if [[ "${EUID}" -ne 0 ]]; then
  echo "This script must be run as root."
  exit 1
fi

mkdir -p "${LOG_DIR}"
chmod 755 "${LOG_DIR}"

chmod +x "${SCRIPT_DIR}/certbot-renew.sh"
chmod +x "${SCRIPT_DIR}/certbot-init.sh"

if pidof systemd > /dev/null 2>&1 && command -v systemctl > /dev/null 2>&1; then
  cp "${SCRIPT_DIR}/${SERVICE_NAME}.service" "${SYSTEMD_DIR}/${SERVICE_NAME}.service"
  cp "${SCRIPT_DIR}/${SERVICE_NAME}.timer" "${SYSTEMD_DIR}/${SERVICE_NAME}.timer"

  systemctl daemon-reload
  systemctl enable --now "${SERVICE_NAME}.timer"

  echo "systemd timer installed and enabled."
  systemctl status "${SERVICE_NAME}.timer" --no-pager
else
  echo "systemd not available. Installing cron fallback."
  CRON_ENTRY="0 3 * * * ${CRON_SCRIPT} >> ${CRON_LOG} 2>&1"
  CURRENT_CRON=$(crontab -l 2>/dev/null || true)
  if echo "${CURRENT_CRON}" | grep -qF "${CRON_SCRIPT}"; then
    echo "Cron entry already exists. Skipping."
  else
    (echo "${CURRENT_CRON}"; echo "${CRON_ENTRY}") | crontab -
    echo "Cron entry added: ${CRON_ENTRY}"
  fi
fi

echo "Log directory: ${LOG_DIR}"
echo "SSL automation installation complete."

#!/usr/bin/env bash
set -euo pipefail

TIMESTAMP=$(date +%Y%m%d-%H%M%S)
BACKUP_DIR=${BACKUP_DIR:-"/tmp"}
LOCAL_FILE="${BACKUP_DIR}/materialhub-backup-${TIMESTAMP}.dump"
LOG_FILE="/var/log/materialhub-backup.log"

POSTGRES_HOST=${POSTGRES_HOST:-"localhost"}
POSTGRES_PORT=${POSTGRES_PORT:-"5432"}
POSTGRES_DB=${POSTGRES_DB:-"materialhub_prod"}
POSTGRES_USER=${POSTGRES_USER:-"materialhub_user"}
AWS_S3_BUCKET=${AWS_S3_BUCKET:-"materialhub-backups"}
SLACK_WEBHOOK_URL=${SLACK_WEBHOOK_URL:-""}

notify_slack() {
    local status="$1"
    local message="$2"
    if [ -n "${SLACK_WEBHOOK_URL}" ]; then
        curl -s -X POST -H 'Content-type: application/json' \
            --data "{\"text\":\"[DB BACKUP ${status}] ${message}\"}" \
            "${SLACK_WEBHOOK_URL}" > /dev/null || true
    fi
}

log_message() {
    echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") $1" | tee -a "${LOG_FILE}"
}

log_message "Starting PostgreSQL backup for database ${POSTGRES_DB} on host ${POSTGRES_HOST}:${POSTGRES_PORT}"

if pg_dump -h "${POSTGRES_HOST}" -p "${POSTGRES_PORT}" -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" --format=custom --file="${LOCAL_FILE}"; then
    BACKUP_SIZE=$(du -h "${LOCAL_FILE}" | cut -f1)
    log_message "Local backup created successfully at ${LOCAL_FILE} (Size: ${BACKUP_SIZE})"
else
    log_message "Error: pg_dump execution failed"
    notify_slack "FAILURE" "pg_dump failed for ${POSTGRES_DB} on ${POSTGRES_HOST}"
    exit 1
fi

S3_DESTINATION="s3://${AWS_S3_BUCKET}/backups/db/$(basename "${LOCAL_FILE}")"
if aws s3 cp "${LOCAL_FILE}" "${S3_DESTINATION}"; then
    log_message "Backup uploaded to ${S3_DESTINATION}"
    notify_slack "SUCCESS" "Backup ${S3_DESTINATION} completed (${BACKUP_SIZE})"
else
    log_message "Error: Failed to upload backup to S3"
    notify_slack "FAILURE" "S3 upload failed for ${LOCAL_FILE} to ${S3_DESTINATION}"
    exit 1
fi

log_message "Applying 30-day retention policy to S3 backups"
CUTOFF_DATE=$(date -d "30 days ago" +%Y%m%d 2>/dev/null || date -v-30d +%Y%m%d)
aws s3 ls "s3://${AWS_S3_BUCKET}/backups/db/" | while read -r line; do
    FILE_DATE=$(echo "$line" | awk '{print $1}' | tr -d '-')
    FILE_NAME=$(echo "$line" | awk '{print $4}')
    if [ -n "$FILE_NAME" ] && [ "$FILE_DATE" -lt "$CUTOFF_DATE" ]; then
        log_message "Removing expired S3 backup: ${FILE_NAME}"
        aws s3 rm "s3://${AWS_S3_BUCKET}/backups/db/${FILE_NAME}"
    fi
done

find "${BACKUP_DIR}" -name "materialhub-backup-*.dump" -type f -mtime +7 -exec rm -f {} \;
log_message "Local retention enforced: backups older than 7 days removed"

log_message "Backup process completed successfully"
exit 0

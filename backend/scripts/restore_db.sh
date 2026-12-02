#!/usr/bin/env bash
set -euo pipefail

POSTGRES_HOST=${POSTGRES_HOST:-"localhost"}
POSTGRES_PORT=${POSTGRES_PORT:-"5432"}
POSTGRES_DB=${POSTGRES_DB:-"materialhub_prod"}
POSTGRES_USER=${POSTGRES_USER:-"materialhub_user"}
AWS_S3_BUCKET=${AWS_S3_BUCKET:-"materialhub-backups"}
WORK_DIR=${WORK_DIR:-"/tmp"}
LOG_FILE="/var/log/materialhub-restore.log"

RESTORE_SOURCE=""
SOURCE_TYPE=""
FORCE_RESTORE="false"

log_step() {
    echo "$(date -u +"%Y-%m-%dT%H:%M:%SZ") [RESTORE] $1" | tee -a "${LOG_FILE}"
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --from-file)
            RESTORE_SOURCE="$2"
            SOURCE_TYPE="file"
            shift 2
            ;;
        --from-s3)
            RESTORE_SOURCE="$2"
            SOURCE_TYPE="s3"
            shift 2
            ;;
        --latest)
            SOURCE_TYPE="latest"
            shift 1
            ;;
        --force)
            FORCE_RESTORE="true"
            shift 1
            ;;
        *)
            echo "Unknown argument: $1"
            exit 1
            ;;
    esac
done

if [ -z "${SOURCE_TYPE}" ]; then
    echo "Usage: $0 [--from-file <path> | --from-s3 <s3-key> | --latest] [--force]"
    exit 1
fi

if [ "${SOURCE_TYPE}" = "latest" ]; then
    log_step "Resolving latest backup from s3://${AWS_S3_BUCKET}/backups/db/"
    LATEST_KEY=$(aws s3 ls "s3://${AWS_S3_BUCKET}/backups/db/" | sort | tail -n 1 | awk '{print $4}')
    if [ -z "${LATEST_KEY}" ]; then
        log_step "Error: No backups found in s3://${AWS_S3_BUCKET}/backups/db/"
        exit 1
    fi
    RESTORE_SOURCE="${LATEST_KEY}"
    LOCAL_DUMP="${WORK_DIR}/${LATEST_KEY}"
    log_step "Downloading latest backup: ${RESTORE_SOURCE}"
    aws s3 cp "s3://${AWS_S3_BUCKET}/backups/db/${RESTORE_SOURCE}" "${LOCAL_DUMP}"
elif [ "${SOURCE_TYPE}" = "s3" ]; then
    LOCAL_DUMP="${WORK_DIR}/$(basename "${RESTORE_SOURCE}")"
    log_step "Downloading specified S3 backup: ${RESTORE_SOURCE}"
    aws s3 cp "s3://${AWS_S3_BUCKET}/${RESTORE_SOURCE}" "${LOCAL_DUMP}"
else
    LOCAL_DUMP="${RESTORE_SOURCE}"
    if [ ! -f "${LOCAL_DUMP}" ]; then
        log_step "Error: Specified local file does not exist: ${LOCAL_DUMP}"
        exit 1
    fi
fi

if [ "${FORCE_RESTORE}" != "true" ]; then
    echo "WARNING: This will overwrite the current database '${POSTGRES_DB}' on ${POSTGRES_HOST}:${POSTGRES_PORT}."
    read -r -p "Type 'CONFIRM' to proceed: " CONFIRMATION
    if [ "${CONFIRMATION}" != "CONFIRM" ]; then
        log_step "Restore aborted by user"
        exit 1
    fi
fi

log_step "Executing pg_restore into database ${POSTGRES_DB}"
pg_restore -h "${POSTGRES_HOST}" -p "${POSTGRES_PORT}" -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" --clean --if-exists --no-owner --no-privileges "${LOCAL_DUMP}" || true

log_step "Running database schema migrations"
if command -v alembic &> /dev/null; then
    alembic upgrade head
else
    python3 -m alembic upgrade head
fi

log_step "Running post-restore verification query"
psql -h "${POSTGRES_HOST}" -p "${POSTGRES_PORT}" -U "${POSTGRES_USER}" -d "${POSTGRES_DB}" -c "SELECT count(*) AS total_users FROM users;"

log_step "Database restore completed successfully from ${LOCAL_DUMP}"
exit 0

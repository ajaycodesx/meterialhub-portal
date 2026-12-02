#!/usr/bin/env bash
set -euo pipefail

GIT_REPO_URL=${GIT_REPO_URL:-"https://github.com/materialhub/materialhub.git"}
INSTALL_DIR=${INSTALL_DIR:-"/opt/materialhub"}
SECRETS_MANAGER_ID=${SECRETS_MANAGER_ID:-"materialhub/prod/env"}
AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION:-"ap-south-1"}
START_TIMESTAMP=$(date +%s)

echo "Starting MaterialHub Full Infrastructure Bare-Metal Restore"

export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y ca-certificates curl gnupg lsb-release git unzip postgresql-client jq

if ! command -v docker &> /dev/null; then
    mkdir -p /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(lsb_release -cs) stable" | tee /etc/apt/sources.list.d/docker.list > /dev/null
    apt-get update -y
    apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
    systemctl enable --now docker
fi

if ! command -v aws &> /dev/null; then
    curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "/tmp/awscliv2.zip"
    unzip -q /tmp/awscliv2.zip -d /tmp
    /tmp/aws/install
    rm -rf /tmp/aws /tmp/awscliv2.zip
fi

mkdir -p "${INSTALL_DIR}"
if [ ! -d "${INSTALL_DIR}/.git" ]; then
    git clone "${GIT_REPO_URL}" "${INSTALL_DIR}"
fi

cd "${INSTALL_DIR}/backend"

aws secretsmanager get-secret-value \
    --region "${AWS_DEFAULT_REGION}" \
    --secret-id "${SECRETS_MANAGER_ID}" \
    --query SecretString \
    --output text > "${INSTALL_DIR}/backend/.env"

cd "${INSTALL_DIR}/backend/deploy"
docker compose -f docker-compose.prod.yml up -d postgres redis

echo "Awaiting PostgreSQL healthy state"
until docker compose -f docker-compose.prod.yml exec -T postgres pg_isready -U materialhub_user -d materialhub_prod; do
    sleep 3
done

chmod +x "${INSTALL_DIR}/backend/scripts/restore_db.sh"
"${INSTALL_DIR}/backend/scripts/restore_db.sh" --latest --force

docker compose -f docker-compose.prod.yml up -d --build

until curl -s -f http://localhost:8000/api/v1/health > /dev/null; do
    sleep 3
done

TOTAL_ELAPSED=$(( $(date +%s) - START_TIMESTAMP ))
echo "Full infrastructure restoration completed in ${TOTAL_ELAPSED} seconds"
echo "All primary application containers running and healthy"
exit 0

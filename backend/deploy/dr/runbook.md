# MaterialHub Disaster Recovery Runbook

## Overview

| Parameter | Value |
|---|---|
| RTO (Recovery Time Objective) | 2 hours |
| RPO (Recovery Point Objective) | 1 hour |
| Backup Frequency | Every 6 hours (automated) |
| Last Reviewed | November 2026 |
| Owner | Platform Engineering Team |

## Contacts and Escalation Path

| Role | Name | Contact | Escalation Order |
|---|---|---|---|
| On-Call Engineer | Rotation | PagerDuty alert | 1st |
| Platform Lead | Platform Lead | Slack: #incidents | 2nd |
| CTO | CTO | Direct call | 3rd |
| AWS Support | AWS | support.aws.amazon.com | External |
| Razorpay Support | Razorpay | dashboard.razorpay.com | External |

**Incident Slack Channel**: `#incidents`  
**Status Page**: Update status.materialhub.in during active incidents  
**PagerDuty**: All alerts routed through PagerDuty with 15-minute escalation

---

## Scenario 1: Backend Service Crash

**Symptoms**: Health endpoint unreachable, 502/503 from Nginx, containers stopped  
**Expected RTO**: 15 minutes

### Response Steps

**Step 1: Assess**
```bash
docker ps -a
docker logs materialhub_backend --tail 100
```

**Step 2: Check Database Connectivity**
```bash
docker exec materialhub_backend python -c "from app.db.session import engine; print(engine.url)"
docker exec materialhub_db pg_isready -U materialhub
```

**Step 3: Restart Backend Container**
```bash
docker compose -f deploy/docker-compose.prod.yml restart backend
sleep 10
curl -f http://localhost:8000/api/v1/health
```

**Step 4: If Restart Fails — Full Redeploy**
```bash
docker compose -f deploy/docker-compose.prod.yml up -d --force-recreate backend
```

**Step 5: Verify Health**
```bash
curl -f https://api.materialhub.in/api/v1/health
docker logs materialhub_backend --tail 50
```

**Step 6: Notify**
- Post recovery confirmation to `#incidents`
- Update status page

---

## Scenario 2: Database Corruption or Failure

**Symptoms**: Backend health check fails with DB error, `pg_isready` returns failure, data inconsistencies  
**Expected RTO**: 45 minutes

### Response Steps

**Step 1: Stop Backend to Prevent Writes**
```bash
docker compose -f deploy/docker-compose.prod.yml stop backend
```

**Step 2: Assess Database State**
```bash
docker exec materialhub_db psql -U materialhub -c "\l"
docker logs materialhub_db --tail 100
```

**Step 3: Identify Last Good Backup**
```bash
aws s3 ls s3://${AWS_S3_BUCKET}/backups/db/ --recursive | sort -k1,2 | tail -20
```
Identify the most recent backup before the incident timestamp.

**Step 4: Restore from S3 Backup**
```bash
cd /opt/materialhub
bash backend/scripts/restore_db.sh --latest
```

Or restore from a specific backup:
```bash
bash backend/scripts/restore_db.sh --from-s3 backups/db/materialhub-backup-YYYYMMDD-HHMMSS.dump
```

**Step 5: Run Migrations**
```bash
docker exec materialhub_backend alembic upgrade head
```

**Step 6: Verify Data Integrity**
```bash
docker exec materialhub_db psql -U materialhub -d materialhub -c "SELECT COUNT(*) FROM users;"
docker exec materialhub_db psql -U materialhub -d materialhub -c "SELECT COUNT(*) FROM orders;"
docker exec materialhub_db psql -U materialhub -d materialhub -c "SELECT COUNT(*) FROM products;"
```

**Step 7: Restart Backend and Verify**
```bash
docker compose -f deploy/docker-compose.prod.yml start backend
sleep 15
curl -f https://api.materialhub.in/api/v1/health
```

**Step 8: Notify**
- Post to `#incidents` with data loss window (time between last backup and incident)
- Notify users if data loss occurred via email through SendGrid
- Document RPO achieved vs target

---

## Scenario 3: Full Server Loss

**Symptoms**: Server unreachable via SSH, all services down, monitoring alerts for all endpoints  
**Expected RTO**: 2 hours

### Response Steps

**Step 1: Confirm Server Loss**
```bash
ping api.materialhub.in
ssh -o ConnectTimeout=10 ubuntu@api.materialhub.in "echo ok"
```
Check AWS EC2 console for instance status.

**Step 2: Provision New Server**

Option A — Terraform:
```bash
cd infrastructure/terraform
terraform apply -var="instance_type=t3.large" -auto-approve
```

Option B — Manual AWS Console:
- Launch EC2 `t3.large` with Ubuntu 22.04 AMI
- Attach existing Security Group with ports 22, 80, 443 open
- Assign existing Elastic IP or note new IP

**Step 3: Run Full Infrastructure Restore**
```bash
scp backend/deploy/dr/infrastructure-restore.sh ubuntu@NEW_SERVER_IP:/tmp/
ssh ubuntu@NEW_SERVER_IP "GIT_REPO_URL=https://github.com/org/materialhub.git bash /tmp/infrastructure-restore.sh"
```

**Step 4: Update DNS**
- In Cloudflare dashboard, update A record for `api.materialhub.in` to new server IP
- Update A records for `buyer.materialhub.in`, `vendor.materialhub.in`, `driver.materialhub.in`, `admin.materialhub.in`
- TTL propagation: allow up to 5 minutes (Cloudflare proxied records propagate instantly)

**Step 5: Verify All Services**
```bash
curl -f https://api.materialhub.in/api/v1/health
curl -f https://buyer.materialhub.in
curl -f https://vendor.materialhub.in
curl -f https://driver.materialhub.in
curl -f https://admin.materialhub.in
```

**Step 6: Notify Users**
- Post incident notice on status page
- Send email to all users via admin panel or SendGrid if data gap exists

---

## Scenario 4: Security Breach

**Symptoms**: Unauthorized access in audit logs, unexpected data exports, security alerts from Sentry, failed login storms  
**Expected RTO**: 30 minutes to isolation; full recovery 4-8 hours

### Response Steps

**Step 1: Isolate Server Immediately**
```bash
# Block all inbound traffic except SSH from your IP
ufw default deny incoming
ufw allow from YOUR_IP to any port 22
ufw enable
```

In AWS Console: modify Security Group to remove all inbound rules except port 22 for your IP.

**Step 2: Preserve Evidence**
```bash
cp /var/log/auth.log /tmp/incident-auth-$(date +%Y%m%d).log
docker logs materialhub_backend > /tmp/incident-backend-$(date +%Y%m%d).log
aws s3 cp /tmp/incident-auth-$(date +%Y%m%d).log s3://${AWS_S3_BUCKET}/incidents/
aws s3 cp /tmp/incident-backend-$(date +%Y%m%d).log s3://${AWS_S3_BUCKET}/incidents/
```

**Step 3: Rotate All Secrets**

Rotate in this order:
1. `SECRET_KEY` in `.env` and AWS Secrets Manager
2. Database password: `ALTER USER materialhub WITH PASSWORD 'new_password';`
3. Razorpay API keys via Razorpay dashboard
4. Twilio credentials via Twilio console
5. SendGrid API key via SendGrid dashboard
6. AWS IAM access keys via IAM console
7. Google Maps API key via Google Cloud console

Update AWS Secrets Manager:
```bash
aws secretsmanager update-secret --secret-id materialhub/prod/env --secret-string "$(cat .env.new)"
```

**Step 4: Revoke All Active Sessions**
```bash
docker exec materialhub_db psql -U materialhub -d materialhub -c "DELETE FROM user_sessions WHERE created_at < NOW();"
```
Or change `SECRET_KEY` to invalidate all existing JWT tokens immediately.

**Step 5: Review Audit Logs**
```bash
docker exec materialhub_db psql -U materialhub -d materialhub \
  -c "SELECT * FROM audit_logs WHERE created_at > NOW() - INTERVAL '24 hours' ORDER BY created_at DESC LIMIT 500;"
```
Identify: which actor, what actions, what data was accessed.

**Step 6: Notify Affected Users**
- Identify affected user accounts from audit logs
- Send breach notification email via SendGrid with:
  - What happened
  - What data may have been accessed
  - Actions taken
  - What users should do (change passwords)

**Step 7: Restore Service**
- After secret rotation and audit review, re-open firewall:
```bash
ufw allow 80
ufw allow 443
ufw reload
```
- Restart all services:
```bash
docker compose -f deploy/docker-compose.prod.yml restart
```

**Step 8: File Incident Report**
- Document full timeline in `#incidents`
- Complete post-incident review template below

---

## Post-Incident Review Template

```
INCIDENT REPORT

Date: 
Incident ID: INC-YYYY-NNN
Severity: P1 / P2 / P3
Duration: HH:MM
Data Loss: Yes / No (if yes, specify window)

TIMELINE
- HH:MM  Incident detected / alert fired
- HH:MM  On-call engineer paged
- HH:MM  Diagnosis completed
- HH:MM  Remediation started
- HH:MM  Service restored
- HH:MM  Post-incident review completed

ROOT CAUSE
(1-3 sentences describing the technical root cause)

IMPACT
- Services affected:
- User-facing impact:
- Data affected:
- Revenue impact estimate:

WHAT WENT WELL
-
-

WHAT WENT WRONG
-
-

ACTION ITEMS
| Item | Owner | Due Date | Status |
|------|-------|----------|--------|
|      |       |          |        |

RTO ACHIEVED: 
RPO ACHIEVED: 
RTO TARGET MET: Yes / No
RPO TARGET MET: Yes / No
```

---

## Pre-Incident Verification Checklist

Run monthly to confirm DR readiness:

- [ ] S3 backup bucket accessible and contains backups from last 6 hours
- [ ] `backup_db.sh` runs without error on staging
- [ ] `restore_db.sh --latest` completes successfully on DR test database
- [ ] All secrets in AWS Secrets Manager are current
- [ ] On-call rotation is up to date in PagerDuty
- [ ] `infrastructure-restore.sh` last tested within 90 days
- [ ] DNS failover records are correct
- [ ] SSL certificates valid for more than 30 days
- [ ] All team members have access to production SSH key
- [ ] Status page credentials accessible by at least 2 team members

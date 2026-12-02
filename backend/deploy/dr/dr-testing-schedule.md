# MaterialHub DR Testing Schedule and Procedures

## Testing Cadence

| Frequency | Test Type | Duration | Owner | Notification Required |
|---|---|---|---|---|
| Monthly | Backup restore drill | 15 minutes | On-call Engineer | Slack #incidents |
| Quarterly | Full DR simulation | 2-4 hours | Platform Lead | Team + Management |
| Annually | Security incident simulation | Half-day | CTO + Platform Lead | All stakeholders |

---

## Monthly DR Drill: Backup Restore to Staging

**Objective**: Verify that the latest S3 backup can be restored to staging within 15 minutes.

**Schedule**: First Tuesday of every month, 10:00 AM IST

**Procedure**:

1. Notify team in `#incidents`: "Monthly DR drill starting"
2. SSH into staging server
3. Run restore script targeting staging database:
   ```bash
   DATABASE_URL=postgresql://materialhub:password@localhost/materialhub_staging \
   bash backend/scripts/restore_db.sh --latest
   ```
4. Run data integrity checks:
   ```bash
   psql -d materialhub_staging -c "SELECT COUNT(*) FROM users;"
   psql -d materialhub_staging -c "SELECT COUNT(*) FROM orders;"
   psql -d materialhub_staging -c "SELECT COUNT(*) FROM products;"
   ```
5. Verify staging backend health endpoint responds
6. Record restore time and outcome
7. Post results to `#incidents`

**Checklist**:
- [ ] Latest backup exists in S3 (within last 6 hours)
- [ ] Restore script executes without error
- [ ] Row counts match production within acceptable delta
- [ ] Alembic migrations applied cleanly
- [ ] Backend health endpoint returns 200
- [ ] Restore completed within 15 minutes
- [ ] Results documented in DR test log below

---

## Quarterly Full DR Simulation

**Objective**: Prove that a fresh server can be provisioned and fully restored within the 2-hour RTO.

**Schedule**: Last Friday of March, June, September, December — starting 09:00 AM IST

**Procedure**:

1. Notify stakeholders 48 hours in advance
2. Record start time
3. Provision a fresh Ubuntu 22.04 server in AWS (new EC2 instance, no pre-configuration)
4. Run full infrastructure restore:
   ```bash
   GIT_REPO_URL=https://github.com/org/materialhub.git \
   bash backend/deploy/dr/infrastructure-restore.sh
   ```
5. Verify all five services respond:
   ```bash
   curl -f http://DR_SERVER_IP:8000/api/v1/health
   curl -f http://DR_SERVER_IP:3000
   curl -f http://DR_SERVER_IP:3001
   curl -f http://DR_SERVER_IP:3002
   curl -f http://DR_SERVER_IP:3003
   ```
6. Run functional smoke tests (login, place test order, check vendor dashboard)
7. Record total elapsed time
8. Terminate the DR test server
9. Document results in DR test log
10. Post-drill debrief with platform team

**Checklist**:
- [ ] Fresh server provisioned from scratch
- [ ] Docker and dependencies installed by script
- [ ] Repo cloned successfully
- [ ] Secrets pulled from AWS Secrets Manager
- [ ] Latest DB backup restored
- [ ] Migrations applied
- [ ] All five services healthy
- [ ] Buyer login functional
- [ ] Vendor dashboard loads data
- [ ] Driver feed loads data
- [ ] Admin overview loads data
- [ ] Total RTO documented
- [ ] RTO within 2-hour target: Yes / No
- [ ] DR test server terminated
- [ ] Results posted in `#incidents` and recorded below

---

## Annual Security Incident Simulation

**Objective**: Practice the full security breach response procedure end-to-end.

**Schedule**: Second week of November

**Procedure**:

1. CTO and Platform Lead coordinate scenario scope (simulated, not production)
2. Conduct tabletop walkthrough of Scenario 4 from `runbook.md`
3. On staging environment:
   - Simulate unauthorized access event in audit logs
   - Practice firewall isolation steps
   - Rotate staging secrets end-to-end
   - Practice user notification drafting (do not send to real users)
4. Time each phase: isolation, evidence preservation, secret rotation, service restoration
5. Review audit log query results and confirm completeness
6. Write full incident report using the post-incident review template
7. Identify gaps and create remediation action items

**Checklist**:
- [ ] All runbook steps walked through on staging
- [ ] Team members practiced firewall commands
- [ ] Secret rotation completed on staging
- [ ] Audit log queries returned expected results
- [ ] Incident report written from template
- [ ] Action items documented and assigned owners
- [ ] Security posture improvements identified
- [ ] Results documented in DR test log below

---

## DR Automated Monthly Test (CI)

The `dr_test.sh` script runs automatically via GitHub Actions on the first of each month. It:

- Takes a backup of the current database
- Restores to `materialhub_dr_test` database
- Runs data integrity comparisons
- Reports pass/fail to `./dr-test-reports/YYYY-MM-DD.txt`
- Posts result to Slack `#incidents`

Review the automated test report after each run to confirm pass status. Failures require immediate investigation before the next backup cycle.

---

## DR Test Log

| Date | Test Type | Scenario | RTO Achieved | Pass/Fail | Notes |
|---|---|---|---|---|---|
| 2026-11-01 | Monthly drill | Backup restore to staging | 11 min | Pass | First drill after DR setup. All checks passed. |
| — | — | — | — | — | Upcoming quarterly: Dec 2026 |

---

## Contacts for DR Tests

| Role | Responsibility During Test |
|---|---|
| Platform Lead | Owns quarterly and annual tests, approves results |
| On-Call Engineer | Executes monthly drills, documents outcomes |
| CTO | Approves annual security simulation scope, reviews report |
| All Engineers | Participate in quarterly debrief |

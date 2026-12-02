# MaterialHub Pre-Launch Security Checklist

## Authentication

| # | Check | Status | Notes |
|---|-------|--------|-------|
| 1 | JWT access token expiry set to 15 minutes or less | [ ] | Configured in `config.py` via `ACCESS_TOKEN_EXPIRE_MINUTES` |
| 2 | JWT refresh token expiry set to 7 days or less | [ ] | Rotate refresh tokens on each use |
| 3 | bcrypt rounds set to >= 12 in password hashing | [ ] | Verify `bcrypt.hashpw(password, bcrypt.gensalt(rounds=12))` |
| 4 | Rate limiting enforced on `POST /api/v1/auth/login` | [ ] | Redis-backed rate limiter: max 10 req/min per IP |
| 5 | Account lockout triggered after 5 consecutive failures | [ ] | Lock for 15 minutes; notify user via email |
| 6 | OTP delivery restricted to verified phone numbers only | [ ] | Prevent OTP enumeration via consistent response timing |
| 7 | Passwords never logged or included in error responses | [ ] | Audit all exception handlers and logging middleware |
| 8 | Secure password reset flow with signed, expiring tokens | [ ] | Tokens expire in 1 hour; single use only |

## Authorization

| # | Check | Status | Notes |
|---|-------|--------|-------|
| 1 | RBAC enforced on every protected endpoint | [ ] | BUYER, VENDOR, DRIVER, ADMIN roles verified in middleware |
| 2 | Cross-role isolation tested end-to-end | [ ] | Buyer cannot access vendor/driver/admin routes |
| 3 | Admin endpoints require 2FA confirmation | [ ] | TOTP or OTP step required for destructive admin actions |
| 4 | Vendor data scoped strictly to their own merchant record | [ ] | `merchant_id` filter applied server-side, never client-supplied |
| 5 | Driver data scoped to their own user record | [ ] | Driver cannot view or modify other drivers' trips |
| 6 | Order ownership verified before any mutation | [ ] | Buyer can only cancel or view their own orders |
| 7 | WebSocket connections authenticated with JWT on connect | [ ] | Invalid or expired JWT disconnects immediately |
| 8 | Role escalation via registration endpoint blocked | [ ] | VENDOR/DRIVER/ADMIN cannot self-register; invite-only |

## API Security

| # | Check | Status | Notes |
|---|-------|--------|-------|
| 1 | Input validation on all request bodies via Pydantic | [ ] | All FastAPI route handlers use typed Pydantic schemas |
| 2 | SQL injection prevention via parameterized queries | [ ] | SQLAlchemy ORM used exclusively; no raw f-string SQL |
| 3 | XSS protection headers present on all responses | [ ] | `X-Content-Type-Options: nosniff`, `X-XSS-Protection: 1; mode=block` |
| 4 | CORS whitelist restricted to known frontend origins | [ ] | No wildcard `*`; list explicit domains in `config.py` |
| 5 | Content-Security-Policy header configured | [ ] | Restrict `script-src`, `style-src`, `img-src` per panel |
| 6 | File upload types and sizes validated server-side | [ ] | Reject non-image/PDF types; max 10 MB per file |
| 7 | Deserialization attacks prevented | [ ] | No `pickle`, `yaml.load`, or `eval` on user input |
| 8 | HTTP methods restricted per endpoint | [ ] | Only declared methods accepted; OPTIONS handled by CORS middleware |
| 9 | Pagination enforced on all list endpoints | [ ] | Default and max page size enforced to prevent DoS |
| 10 | Error messages do not leak internal stack traces | [ ] | Generic 500 response in production; details logged internally |

## Infrastructure

| # | Check | Status | Notes |
|---|-------|--------|-------|
| 1 | Firewall allows only ports 80 and 443 from public | [ ] | UFW rules verified via `firewall-setup.sh` |
| 2 | SSH access restricted to key-based authentication | [ ] | `PasswordAuthentication no` in `/etc/ssh/sshd_config` |
| 3 | Root SSH login disabled | [ ] | `PermitRootLogin no` in `/etc/ssh/sshd_config` |
| 4 | fail2ban active for SSH and Nginx login abuse | [ ] | Configured via `fail2ban-materialhub.conf` |
| 5 | PostgreSQL port 5432 blocked from public internet | [ ] | UFW deny rule applied; Postgres binds to `127.0.0.1` only |
| 6 | Redis port 6379 blocked from public internet | [ ] | UFW deny rule applied; Redis binds to `127.0.0.1` only |
| 7 | Docker socket not exposed to untrusted containers | [ ] | Only monitoring sidecar has socket mount with read-only flag |
| 8 | Nginx runs as non-root user | [ ] | `worker_processes` running as `www-data` |
| 9 | OS packages updated and unattended-upgrades enabled | [ ] | `apt-get upgrade` applied; `unattended-upgrades` configured |
| 10 | SSH port changed from default 22 if possible | [ ] | Optional; update `ufw allow` rule and fail2ban config accordingly |

## Data Protection

| # | Check | Status | Notes |
|---|-------|--------|-------|
| 1 | PII fields encrypted at rest in PostgreSQL | [ ] | Use `pgcrypto` extension or application-level AES-256 for sensitive columns |
| 2 | S3 server-side encryption enabled on all buckets | [ ] | `SSE-S3` or `SSE-KMS` policy applied; verified in AWS Console |
| 3 | S3 buckets not publicly accessible | [ ] | Block Public Access settings enabled; bucket policy audited |
| 4 | Database backups encrypted at rest | [ ] | RDS automated backups with KMS key; or pg_dump piped through gpg |
| 5 | Audit log retention set to minimum 1 year | [ ] | Log rotation or archival to S3 Glacier after 90 days |
| 6 | PII excluded from application logs | [ ] | Log redaction middleware strips passwords, phone numbers, Aadhaar |
| 7 | HTTPS enforced end-to-end (no HTTP fallback in production) | [ ] | Nginx `return 301 https://` on port 80 |
| 8 | TLS 1.2 minimum; TLS 1.3 preferred | [ ] | `ssl_protocols TLSv1.2 TLSv1.3;` in Nginx config |

## Dependencies

| # | Check | Status | Notes |
|---|-------|--------|-------|
| 1 | `pip audit` returns zero vulnerabilities | [ ] | Run `pip audit` in backend virtualenv; fix or pin safe versions |
| 2 | `npm audit --audit-level=high` clean for all panels | [ ] | Run in buyer, vendor, driver, admin directories |
| 3 | Docker base images scanned with Trivy | [ ] | `trivy image <image>` in CI; fail on CRITICAL severity |
| 4 | No deprecated or unmaintained packages in use | [ ] | Review `pip list --outdated` and `npm outdated` |
| 5 | Python version pinned to supported release (3.11+) | [ ] | Dockerfile `FROM python:3.11-slim` |
| 6 | Node.js version pinned to LTS release (20+) | [ ] | Dockerfile `FROM node:20-alpine` |
| 7 | Dependency lock files committed and not modified at runtime | [ ] | `requirements.txt` and `package-lock.json` committed |

## Secrets Management

| # | Check | Status | Notes |
|---|-------|--------|-------|
| 1 | No secrets committed to version control | [ ] | Run `git log --all -p | grep -E "(SECRET|PASSWORD|API_KEY)"` |
| 2 | `.env` files excluded from git via `.gitignore` | [ ] | Verify `.gitignore` includes `.env`, `.env.local`, `.env.production` |
| 3 | All production secrets stored in AWS Secrets Manager | [ ] | Backend reads secrets via boto3 at startup |
| 4 | Secret rotation policy in place | [ ] | Razorpay, Twilio, SendGrid keys rotated every 90 days |
| 5 | `SECRET_KEY` for JWT is at least 64 characters of random bytes | [ ] | Generated with `openssl rand -hex 64` |
| 6 | Database credentials not hardcoded anywhere | [ ] | Only loaded from environment variables |
| 7 | Third-party webhook signatures verified | [ ] | Razorpay payment webhook verifies `X-Razorpay-Signature` |

## Monitoring and Alerting

| # | Check | Status | Notes |
|---|-------|--------|-------|
| 1 | Sentry DSN configured and error tracking active | [ ] | `SENTRY_DSN` set in production environment |
| 2 | Sentry alerts for unhandled exceptions configured | [ ] | Slack or PagerDuty integration set in Sentry project settings |
| 3 | Uptime monitoring active for all five domains | [ ] | api, buyer, vendor, driver, admin subdomains monitored |
| 4 | PagerDuty or equivalent on-call rotation active | [ ] | At least one escalation level with phone alerts |
| 5 | Health check endpoints responding correctly | [ ] | `GET /api/v1/health` returns 200 within 2 seconds |
| 6 | Anomaly alerts for spike in 4xx/5xx error rates | [ ] | CloudWatch or Datadog alert if error rate > 5% over 5 minutes |
| 7 | Audit log stream reviewed weekly | [ ] | Admin panel displays audit log; alerts on SECURITY_ALERT action type |
| 8 | Failed login attempt alerting configured | [ ] | Alert if more than 20 failed logins per user within 10 minutes |

## Pre-Launch Sign-Off

| Role | Name | Date | Signature |
|------|------|------|-----------|
| Engineering Lead | | | |
| Security Reviewer | | | |
| Product Owner | | | |
| DevOps Owner | | | |

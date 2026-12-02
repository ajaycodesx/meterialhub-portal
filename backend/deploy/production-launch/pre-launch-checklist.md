# MaterialHub — Production Go-Live Checklist

Complete every item below before directing live traffic to production. Each section must be fully checked before moving to the next.

---

## 1. Environment Configuration

- [ ] `SECRET_KEY` is a 64-character random string — not the development placeholder
- [ ] `DATABASE_URL` points to the production PostgreSQL instance
- [ ] `ENVIRONMENT=production` and `DEBUG=false` are set
- [ ] `ALLOWED_ORIGINS` lists all five production subdomains only
- [ ] `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` are live (not test) credentials
- [ ] `SENDGRID_API_KEY` is set and the sender identity is verified
- [ ] `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and `TWILIO_FROM_NUMBER` are set
- [ ] `GOOGLE_MAPS_API_KEY` is set with Maps JavaScript API and Geocoding API enabled
- [ ] `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and `S3_BUCKET_NAME` are set
- [ ] `SENTRY_DSN` is set and pointing to the production project
- [ ] `REDIS_URL` points to the production Redis instance
- [ ] `.env` file is not tracked in git and is not world-readable (`chmod 600 .env`)

---

## 2. Database

- [ ] Production PostgreSQL instance is running and reachable from the backend
- [ ] `alembic upgrade head` has been run with zero errors
- [ ] `alembic current` shows the latest revision head
- [ ] All tables exist: `users`, `merchants`, `categories`, `deals`, `commodity_rates`, `products`, `orders`, `order_items`, `delivery_trips`, `boq_quotes`, `audit_logs`
- [ ] Development seed data has been cleared (`SEED_DATA=false` or seed table wiped)
- [ ] Production admin user created with a strong password
- [ ] Database backup has been taken and restore tested before go-live
- [ ] Automated backup schedule is active (daily snapshots, 30-day retention)
- [ ] `pg_hba.conf` restricts connections to application server IPs only

---

## 3. SSL Certificates

- [ ] Let's Encrypt certificates have been issued for all five subdomains
- [ ] Certificate validity: `openssl s_client -connect api.materialhub.in:443 -servername api.materialhub.in` returns a valid chain
- [ ] Certificates do not expire within 90 days (auto-renewal timer is active)
- [ ] Nginx is serving HTTPS on port 443 for all subdomains
- [ ] HTTP on port 80 redirects to HTTPS with 301
- [ ] [SSL Labs test](https://www.ssllabs.com/ssltest/) returns **A+** rating for `api.materialhub.in`
- [ ] HSTS header is present: `Strict-Transport-Security: max-age=63072000; includeSubDomains`

---

## 4. DNS

- [ ] A record `api.materialhub.in` resolves to the correct server IP
- [ ] A record `buyer.materialhub.in` resolves to the correct server IP
- [ ] A record `vendor.materialhub.in` resolves to the correct server IP
- [ ] A record `driver.materialhub.in` resolves to the correct server IP
- [ ] A record `admin.materialhub.in` resolves to the correct server IP
- [ ] MX record for `materialhub.in` points to `mx.sendgrid.net`
- [ ] SPF TXT record is present: `v=spf1 include:sendgrid.net ~all`
- [ ] SendGrid DKIM CNAME records verified in SendGrid dashboard (green checkmarks)
- [ ] DMARC TXT record is present at `_dmarc.materialhub.in`
- [ ] DNS propagation confirmed globally via [whatsmydns.net](https://www.whatsmydns.net)

---

## 5. Service Health Checks

All endpoints must return HTTP 200:

- [ ] `curl -sf https://api.materialhub.in/api/v1/health` → 200
- [ ] `https://buyer.materialhub.in` loads without errors (browser check)
- [ ] `https://vendor.materialhub.in` loads without errors (browser check)
- [ ] `https://driver.materialhub.in` loads without errors (browser check)
- [ ] `https://admin.materialhub.in` loads without errors (browser check)
- [ ] All five Docker containers are in `healthy` state: `docker compose ps`

---

## 6. Payment Gateway

- [ ] Razorpay dashboard shows live mode is active (not test mode)
- [ ] `POST /api/v1/payment/create-order` returns a valid Razorpay order ID
- [ ] A test payment of INR 1.00 completes successfully via Razorpay Checkout
- [ ] Payment verification webhook receives and validates the signature
- [ ] Razorpay webhook URL (`https://api.materialhub.in/api/v1/payment/webhook`) is registered in the Razorpay dashboard
- [ ] Refund endpoint processes a test refund successfully

---

## 7. Email Delivery (SendGrid)

- [ ] SendGrid sender identity `noreply@materialhub.in` is verified
- [ ] Send a test order confirmation email from the application; confirm receipt in inbox
- [ ] Email does not land in spam
- [ ] [mail-tester.com](https://www.mail-tester.com) score is 9/10 or higher
- [ ] SendGrid activity feed shows the test email as **Delivered**
- [ ] Unsubscribe link is present in transactional emails

---

## 8. SMS / OTP (Twilio)

- [ ] Twilio account is on a paid plan (trial accounts cannot send to unverified numbers)
- [ ] `POST /api/v1/driver/request-delivery-otp` sends an SMS to a test driver number
- [ ] OTP is received within 15 seconds
- [ ] `POST /api/v1/driver/verify-delivery-otp` with the correct OTP returns 200
- [ ] Invalid OTP returns a 400 error after 3 failed attempts

---

## 9. WebSocket

- [ ] WebSocket connection to `wss://api.materialhub.in/api/v1/ws/connect?token=JWT` establishes successfully
- [ ] Nginx `Upgrade` and `Connection` proxy headers are configured correctly
- [ ] A test order status update event is received by a connected buyer client
- [ ] Connection survives a 60-second idle period without being dropped
- [ ] Reconnection logic in the buyer, vendor, and driver panels works after a disconnect

---

## 10. Google Maps API

- [ ] `GET /api/v1/driver/feed` returns location data (not simulation mode)
- [ ] Geocoding API call succeeds: a test address resolves to coordinates
- [ ] Reverse geocoding returns a human-readable address from coordinates
- [ ] Distance Matrix returns a valid travel time between two coordinates
- [ ] Google Cloud Console shows the Maps API key is restricted to the production server IP

---

## 11. Object Storage (AWS S3)

- [ ] S3 bucket `materialhub-production` exists in `ap-south-1`
- [ ] Bucket policy blocks all public access (private ACL)
- [ ] Test file upload via `POST /api/v1/storage/upload` succeeds
- [ ] Presigned URL download returns the file within 15 minutes of expiry
- [ ] IAM user has only `s3:GetObject`, `s3:PutObject`, `s3:DeleteObject` permissions on the bucket
- [ ] Server-side encryption (AES-256) is enabled on the bucket

---

## 12. Admin Panel

- [ ] Admin login with production admin credentials succeeds
- [ ] `GET /api/v1/admin/overview` returns real platform metrics
- [ ] Merchant verification toggle works (activates/deactivates a test merchant)
- [ ] Commodity rates can be published from the admin panel
- [ ] Audit log stream displays recent events
- [ ] Admin panel is accessible only from allowlisted IPs (optional but recommended)

---

## 13. Data Integrity

- [ ] All development/seed users have been deleted or deactivated
- [ ] No test orders exist in the production database
- [ ] Production admin user password is not the default seeded password
- [ ] `is_verified=false` for all newly registered buyers (OTP verification required)
- [ ] No `SEED_DATA=true` in production `.env`

---

## 14. Backups

- [ ] Automated daily database backup script is active (`backup-db.sh` cron job or cloud snapshot)
- [ ] Latest backup has been restored to a staging instance and verified
- [ ] Backup retention policy: 30 days minimum
- [ ] S3 versioning is enabled on the storage bucket
- [ ] Disaster recovery runbook is documented and accessible to the team

---

## 15. Monitoring and Alerts

- [ ] Sentry project receives a test error event from the production backend
- [ ] Sentry alerts are configured for: unhandled exceptions, error rate spike, slow transactions
- [ ] Alert email/Slack notifications are routed to the on-call team
- [ ] Uptime monitor (e.g., UptimeRobot or Sentry Crons) is checking `https://api.materialhub.in/api/v1/health` every 1 minute
- [ ] Alert fires within 2 minutes if the health endpoint goes down

---

## 16. Load Testing

- [ ] k6 load test completed: `k6 run load-test/k6-load-test.js`
- [ ] 100 concurrent virtual users sustained for 10 minutes without errors
- [ ] p95 response time for `GET /api/v1/buyer/home` is under 500ms under load
- [ ] No 5xx errors during the load test run
- [ ] Database connection pool did not exhaust during the test
- [ ] Redis did not hit memory limits during the test

---

## 17. SSL Labs Rating

- [ ] [SSL Labs test](https://www.ssllabs.com/ssltest/analyze.html?d=api.materialhub.in) returns **A+**
- [ ] No weak cipher suites (RC4, 3DES, export ciphers) are enabled
- [ ] TLS 1.0 and TLS 1.1 are disabled
- [ ] OCSP stapling is enabled
- [ ] Certificate chain is complete (no missing intermediates)

---

## Final Sign-Off

| Item | Owner | Verified By | Date |
|---|---|---|---|
| Environment configuration | DevOps | | |
| Database migrations | Backend | | |
| SSL certificates | DevOps | | |
| DNS propagation | DevOps | | |
| Payment gateway | Backend | | |
| Email delivery | Backend | | |
| SMS OTP | Backend | | |
| Load testing | QA | | |
| SSL Labs A+ | DevOps | | |

Production launch is authorized only when all checkboxes above are checked and the sign-off table is complete.

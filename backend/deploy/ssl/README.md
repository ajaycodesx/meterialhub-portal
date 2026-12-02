# SSL Certificate Automation — MaterialHub

## Prerequisites

- Docker installed and running on the production server
- Nginx container running via `docker-compose.prod.yml`
- Port 80 open and routed to the Nginx webroot at `/var/www/certbot`
- DNS A records for all five domains pointing to the server IP:
  - `api.materialhub.in`
  - `buyer.materialhub.in`
  - `vendor.materialhub.in`
  - `driver.materialhub.in`
  - `admin.materialhub.in`
- Root or sudo access on the host
- `openssl` available on the host (for expiry checks)

## Initial Setup

**Step 1.** Deploy the production stack so Nginx is serving the webroot challenge path:

```bash
cd /opt/materialhub/deploy
docker compose -f docker-compose.prod.yml up -d nginx
```

**Step 2.** Run the initial certificate generation script:

```bash
chmod +x /opt/materialhub/deploy/ssl/certbot-init.sh
sudo /opt/materialhub/deploy/ssl/certbot-init.sh
```

The script requests a certificate for each domain, copies `fullchain.pem` and `privkey.pem` to `./ssl/`, then reloads Nginx.

**Step 3.** Install the automated renewal system:

```bash
chmod +x /opt/materialhub/deploy/ssl/install-ssl-automation.sh
sudo /opt/materialhub/deploy/ssl/install-ssl-automation.sh
```

This installs and enables the systemd timer (or a cron fallback if systemd is unavailable).

## How Renewal Works

The renewal system runs `certbot renew` daily at 03:00 (server local time) with up to one hour of random jitter to avoid thundering-herd load on Let's Encrypt.

Certbot only performs a renewal when a certificate has fewer than 30 days remaining. After a successful renewal, Nginx is reloaded gracefully so the new certificate is served without downtime.

If renewal fails and `SLACK_WEBHOOK_URL` is set in the environment, an alert is posted to the configured Slack channel.

All renewal activity is logged to `/var/log/materialhub/certbot-renew.log`.

## Manual Renewal

To trigger a renewal immediately outside the scheduled window:

```bash
sudo /opt/materialhub/deploy/ssl/certbot-renew.sh
```

Or via systemd:

```bash
sudo systemctl start certbot-renew.service
```

## Troubleshooting

**Check timer status:**

```bash
systemctl status certbot-renew.timer
```

**List upcoming timer triggers:**

```bash
systemctl list-timers certbot-renew.timer
```

**View service logs via journald:**

```bash
journalctl -u certbot-renew.service -n 100 --no-pager
```

**View file-based renewal log:**

```bash
tail -f /var/log/materialhub/certbot-renew.log
```

**Re-enable the timer if disabled:**

```bash
systemctl enable --now certbot-renew.timer
systemctl daemon-reload
```

## Certificate Expiry Check

To inspect the expiry date of a certificate directly:

```bash
openssl x509 -enddate -noout \
  -in /opt/materialhub/certbot/conf/live/api.materialhub.in/fullchain.pem
```

Replace `api.materialhub.in` with any of the five domain names to check that domain's certificate.

To check all five at once:

```bash
for domain in api buyer vendor driver admin; do
  echo -n "${domain}.materialhub.in: "
  openssl x509 -enddate -noout \
    -in /opt/materialhub/certbot/conf/live/${domain}.materialhub.in/fullchain.pem
done
```

# DNS Configuration Guide — materialhub.in

## Overview

This guide covers DNS record setup for all MaterialHub subdomains across GoDaddy, Namecheap, and AWS Route 53, plus email authentication records and Cloudflare proxy configuration.

---

## Required A Records

Replace `YOUR_SERVER_IP` with the public IPv4 address of your production server.

| Hostname | Type | Value | TTL |
|---|---|---|---|
| `api.materialhub.in` | A | `YOUR_SERVER_IP` | 300 |
| `buyer.materialhub.in` | A | `YOUR_SERVER_IP` | 300 |
| `vendor.materialhub.in` | A | `YOUR_SERVER_IP` | 300 |
| `driver.materialhub.in` | A | `YOUR_SERVER_IP` | 300 |
| `admin.materialhub.in` | A | `YOUR_SERVER_IP` | 300 |

> **TTL Strategy:** Use TTL 300 (5 minutes) during launch week so changes propagate quickly. After 7 days of stable operation, increase to 86400 (24 hours) to reduce DNS lookup overhead.

---

## GoDaddy — Step-by-Step

1. Log in to [godaddy.com](https://godaddy.com) and navigate to **My Products**.
2. Click **DNS** next to `materialhub.in`.
3. Click **Add New Record** for each subdomain:
   - Type: **A**
   - Name: `api` (GoDaddy appends the root domain automatically)
   - Value: `YOUR_SERVER_IP`
   - TTL: **600 seconds** (GoDaddy minimum; use 300 when available)
4. Repeat for `buyer`, `vendor`, `driver`, `admin`.
5. Click **Save** after all records are entered.
6. Navigate to the **MX** tab and add email records as described in the Email Records section below.

---

## Namecheap — Step-by-Step

1. Log in to [namecheap.com](https://namecheap.com) and go to **Domain List**.
2. Click **Manage** next to `materialhub.in`.
3. Select the **Advanced DNS** tab.
4. Under **Host Records**, click **Add New Record**:
   - Type: **A Record**
   - Host: `api`
   - Value: `YOUR_SERVER_IP`
   - TTL: **300**
5. Repeat for `buyer`, `vendor`, `driver`, `admin`.
6. Click the checkmark to save each record.

---

## AWS Route 53 — Step-by-Step

1. Open the [Route 53 Console](https://console.aws.amazon.com/route53/).
2. Click **Hosted zones** and select `materialhub.in`.
3. Click **Create record** for each subdomain:
   - Record name: `api`
   - Record type: **A**
   - Value: `YOUR_SERVER_IP`
   - TTL: `300`
   - Routing policy: **Simple routing**
4. Click **Create records**.
5. Repeat for `buyer`, `vendor`, `driver`, `admin`.

For Route 53 Alias records pointing to an Application Load Balancer, choose **Alias** instead of a plain A record and select your ALB from the dropdown.

---

## Email DNS Records (SendGrid)

### MX Record

| Hostname | Type | Priority | Value | TTL |
|---|---|---|---|---|
| `materialhub.in` | MX | `10` | `mx.sendgrid.net` | 3600 |

### SendGrid Domain Authentication CNAME

Replace `em1234` with the prefix provided in your SendGrid **Sender Authentication** dashboard.

| Hostname | Type | Value | TTL |
|---|---|---|---|
| `em1234.materialhub.in` | CNAME | `u1234567.wl.sendgrid.net` | 3600 |
| `s1._domainkey.materialhub.in` | CNAME | `s1.domainkey.u1234567.wl.sendgrid.net` | 3600 |
| `s2._domainkey.materialhub.in` | CNAME | `s2.domainkey.u1234567.wl.sendgrid.net` | 3600 |

Exact CNAME targets are displayed in **Settings → Sender Authentication → Authenticate Your Domain** in the SendGrid dashboard. Copy them exactly from there.

### SPF Record

| Hostname | Type | Value | TTL |
|---|---|---|---|
| `materialhub.in` | TXT | `v=spf1 include:sendgrid.net ~all` | 3600 |

If you have an existing SPF record, merge by appending `include:sendgrid.net` before the `~all` terminator. Never create two TXT SPF records on the same hostname.

### DKIM Record

SendGrid generates a DKIM public key after domain authentication. Copy the TXT record value from the SendGrid dashboard:

| Hostname | Type | Value | TTL |
|---|---|---|---|
| `s1._domainkey.materialhub.in` | CNAME | _(from SendGrid dashboard)_ | 3600 |

If you use custom DKIM instead of SendGrid-managed CNAME-based DKIM:

| Hostname | Type | Value | TTL |
|---|---|---|---|
| `mail._domainkey.materialhub.in` | TXT | `v=DKIM1; k=rsa; p=YOUR_PUBLIC_KEY_HERE` | 3600 |

### DMARC Record

| Hostname | Type | Value | TTL |
|---|---|---|---|
| `_dmarc.materialhub.in` | TXT | `v=DMARC1; p=none; rua=mailto:dmarc@materialhub.in; ruf=mailto:dmarc@materialhub.in; fo=1` | 3600 |

Start with `p=none` (monitor only). After 30 days of clean reporting, escalate to `p=quarantine`, then `p=reject`.

---

## Cloudflare Proxy Setup

### Adding the Domain to Cloudflare

1. Log in to [cloudflare.com](https://cloudflare.com) and click **Add a Site**.
2. Enter `materialhub.in` and choose the **Free** or **Pro** plan.
3. Cloudflare scans existing DNS records. Review and confirm all A records were imported.
4. Update your domain registrar's nameservers to the two Cloudflare nameservers shown (e.g., `aria.ns.cloudflare.com`, `leo.ns.cloudflare.com`).
5. Wait for nameserver propagation (typically 15–60 minutes).

### Proxy Status per Subdomain

| Subdomain | Proxy Status | Reason |
|---|---|---|
| `api.materialhub.in` | DNS-only (grey cloud) | WebSocket and API latency sensitivity |
| `buyer.materialhub.in` | Proxied (orange cloud) | CDN caching and DDoS protection |
| `vendor.materialhub.in` | Proxied (orange cloud) | CDN caching and DDoS protection |
| `driver.materialhub.in` | DNS-only (grey cloud) | Real-time GPS and WebSocket traffic |
| `admin.materialhub.in` | Proxied (orange cloud) | Access control and DDoS protection |

To toggle proxy status: in Cloudflare DNS settings, click the cloud icon next to each record. Orange = proxied; grey = DNS-only.

### Recommended Cloudflare Settings

- **SSL/TLS mode**: Full (Strict) — your origin must have a valid certificate.
- **Always Use HTTPS**: On (under SSL/TLS → Edge Certificates).
- **Minimum TLS Version**: TLS 1.2.
- **Automatic HTTPS Rewrites**: On.
- **HTTP/2**: On (enabled by default).
- **Brotli**: On (under Speed → Optimization).

---

## Verification Commands

After records are published, verify propagation from your terminal:

```bash
nslookup api.materialhub.in
```

```bash
dig api.materialhub.in A +short
```

```bash
dig buyer.materialhub.in A +short
dig vendor.materialhub.in A +short
dig driver.materialhub.in A +short
dig admin.materialhub.in A +short
```

Verify MX records:

```bash
dig materialhub.in MX +short
```

Verify TXT / SPF records:

```bash
dig materialhub.in TXT +short
dig _dmarc.materialhub.in TXT +short
```

Verify CNAME (SendGrid DKIM):

```bash
dig s1._domainkey.materialhub.in CNAME +short
dig s2._domainkey.materialhub.in CNAME +short
```

---

## DNS Propagation Checkers

Use these tools to verify worldwide propagation status:

- [https://www.whatsmydns.net](https://www.whatsmydns.net) — visual global propagation map
- [https://dnschecker.org](https://dnschecker.org) — per-country resolver check
- [https://toolbox.googleapps.com/apps/dig/](https://toolbox.googleapps.com/apps/dig/) — Google's authoritative dig tool
- [https://mxtoolbox.com/SuperTool.aspx](https://mxtoolbox.com/SuperTool.aspx) — MX, SPF, DMARC verification
- [https://dmarcian.com/dmarc-inspector/](https://dmarcian.com/dmarc-inspector/) — DMARC record inspector
- [https://www.mail-tester.com](https://www.mail-tester.com) — end-to-end email deliverability score

---

## TTL Transition Checklist

- [ ] Launch day: all A records set to TTL 300
- [ ] After 7 days stable: update all A records to TTL 86400
- [ ] MX and TXT records: keep at 3600 (email records rarely change)
- [ ] DMARC: keep at 3600

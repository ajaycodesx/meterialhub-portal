# MaterialHub Multi-Region Deployment Guide

## Overview

MaterialHub is deployed across two AWS regions to minimize latency for users in India and South-East Asia and to provide geographic redundancy.

| Role | Region | AWS Code | City |
|------|--------|----------|------|
| Primary | ap-south-1 | Mumbai | Mumbai, India |
| Secondary | ap-southeast-1 | Singapore | Singapore |

---

## Architecture

```
Cloudflare Edge (Global)
        |
        |-- [India traffic]       --> ap-south-1  (Mumbai)   [Primary]
        |-- [SEA traffic]         --> ap-southeast-1 (Singapore) [Secondary]
        |-- [All other traffic]   --> ap-south-1  (Mumbai)   [Default]
```

Each region runs:
- 3x Backend replicas (Docker Swarm)
- 1x PostgreSQL primary (write)
- 1x PostgreSQL streaming replica (read)
- 3x Redis Sentinel nodes
- 2x Nginx load balancers

---

## Cloudflare Geo-Based Routing

### Load Balancer Setup

1. Create a Cloudflare Load Balancer for each apex hostname:
   - `api.materialhub.in`
   - `buyer.materialhub.in`
   - `vendor.materialhub.in`
   - `driver.materialhub.in`
   - `admin.materialhub.in`

2. Create two origin pools per hostname:

**Pool: mumbai**
```
Origin name:   mumbai-origin
Address:       <Mumbai server public IP>
Weight:        1
Health check:  /api/v1/health (HTTPS, every 60s)
```

**Pool: singapore**
```
Origin name:   singapore-origin
Address:       <Singapore server public IP>
Weight:        1
Health check:  /api/v1/health (HTTPS, every 60s)
```

3. Create a Geo Routing policy:

| Region | Pool | Fallback |
|--------|------|----------|
| IN (India) | mumbai | singapore |
| SG, MY, TH, ID, PH, VN, MM, KH, LA, BN | singapore | mumbai |
| Default | mumbai | singapore |

### Cloudflare Health Check Configuration

```json
{
  "name": "materialhub-health",
  "type": "HTTPS",
  "path": "/api/v1/health",
  "interval": 60,
  "timeout": 5,
  "retries": 2,
  "expected_codes": "200",
  "follow_redirects": false,
  "allow_insecure": false
}
```

---

## DNS Failover

Each region uses a dedicated DNS record as the pool origin:

```
ap-south-1.materialhub.in     A   <Mumbai IP>     TTL 60
ap-southeast-1.materialhub.in A   <Singapore IP>  TTL 60
```

Cloudflare health checks monitor both origins every 60 seconds. If Mumbai becomes unhealthy (2 consecutive failures), Cloudflare automatically reroutes all traffic, including Indian traffic, to Singapore until Mumbai recovers.

Recommended TTL for load-balanced records: 60 seconds to allow fast failover propagation.

---

## Database Replication Across Regions

### Option A — AWS RDS Multi-AZ with Cross-Region Read Replica (Recommended for Production)

1. Create an RDS PostgreSQL 16 instance in `ap-south-1` (Mumbai) as the **primary write node**.
2. Enable Multi-AZ for automatic standby failover within the primary region.
3. Create a **cross-region read replica** in `ap-southeast-1` (Singapore):

```bash
aws rds create-db-instance-read-replica \
  --db-instance-identifier materialhub-replica-sg \
  --source-db-instance-identifier materialhub-primary-mumbai \
  --source-region ap-south-1 \
  --db-instance-class db.t4g.medium \
  --region ap-southeast-1 \
  --multi-az \
  --storage-encrypted \
  --kms-key-id <kms-key-arn-sg-region>
```

4. The Singapore backend services use `DATABASE_REPLICA_URL` pointing to the Singapore read replica for all read queries.
5. All write operations route to Mumbai primary regardless of which region handles the HTTP request.

### Option B — Self-Managed PostgreSQL Streaming Replication

If using self-managed PostgreSQL, configure the Singapore replica as a hot standby streaming from Mumbai:

**On Singapore replica, `postgresql.auto.conf`:**

```
primary_conninfo = 'host=ap-south-1.materialhub.in port=5432 user=replicator password=<secret> sslmode=require'
primary_slot_name = 'singapore_replica_slot'
recovery_target_timeline = 'latest'
```

**On Mumbai primary, create the replication slot:**

```sql
SELECT pg_create_physical_replication_slot('singapore_replica_slot');
```

**Network requirement:** TCP port 5432 open between Mumbai and Singapore over a VPC peering connection or AWS Transit Gateway. Never expose PostgreSQL directly to the public internet.

### WAL Latency Expectations

| Scenario | Approximate Replication Lag |
|----------|-----------------------------|
| Same-region streaming | < 100ms |
| Cross-region (Mumbai to Singapore) | 50ms - 300ms depending on network |
| During peak write load | Up to 1s lag on replica |

Reads that require strict consistency must be routed to the primary. Analytics, dashboard reads, catalog reads, and feed reads may safely use the replica.

---

## Application Configuration Per Region

Each region's `.env` file uses environment-specific database URLs:

**Mumbai (ap-south-1) `.env`:**
```
DATABASE_URL=postgresql+asyncpg://user:pass@postgres-primary:5432/materialhub
DATABASE_REPLICA_URL=postgresql+asyncpg://user:pass@postgres-replica:5432/materialhub
REGION=ap-south-1
```

**Singapore (ap-southeast-1) `.env`:**
```
DATABASE_URL=postgresql+asyncpg://user:pass@mumbai-primary.materialhub.internal:5432/materialhub
DATABASE_REPLICA_URL=postgresql+asyncpg://user:pass@postgres-replica:5432/materialhub
REGION=ap-southeast-1
```

The Singapore region sends all writes to the Mumbai primary over the cross-region private link and reads from its local replica.

---

## Data Sovereignty — Indian User Data

MaterialHub processes transactions for Indian buyers, vendors, and construction sites. The following data residency rules apply:

### Data Always Stored in Mumbai (ap-south-1)

- User accounts, authentication records, and KYC data
- Order records, payment records, and GST invoices
- Delivery trip data and OTP verification logs
- Audit logs for all sensitive operations
- Razorpay payment webhooks and verification signatures
- Aadhaar-linked vendor verification records (if applicable)

### Data That May Reside in Singapore (ap-southeast-1)

- Read replica data (derived from Mumbai primary, automatically replicated)
- Cloudflare edge cache of static assets (JS, CSS, images)
- Anonymized telemetry and performance metrics

### Compliance Notes

1. The primary write database resides exclusively in `ap-south-1` (Mumbai), within Indian territorial jurisdiction.
2. Cross-region replication to Singapore is used for performance only (read offloading). No personal data originates in Singapore.
3. S3 buckets for invoices, BOQ files, and delivery photos must be created in `ap-south-1` with S3 Object Lock and versioning enabled.
4. If the Information Technology (Intermediary Guidelines and Digital Media Ethics Code) Rules, 2021 require data localization for certain categories, disable cross-region read replica and serve all traffic from Mumbai exclusively.
5. Cloudflare's Terms of Service and Data Processing Agreement must be signed before enabling Cloudflare geo-routing in production.

---

## Deployment Steps

### Initial Multi-Region Deployment

```bash
# 1. Deploy Mumbai (primary)
ssh ubuntu@<mumbai-ip>
cd /opt/materialhub
docker stack deploy -c backend/deploy/docker-compose.ha.yml materialhub

# 2. Run database migrations on Mumbai primary
docker exec -it $(docker ps -q -f name=backend) alembic upgrade head

# 3. Seed initial data on Mumbai primary
docker exec -it $(docker ps -q -f name=backend) python seed.py

# 4. Wait for replication lag to clear (monitor pg_stat_replication)
psql -h postgres-primary -U materialhub_user -c "SELECT * FROM pg_stat_replication;"

# 5. Deploy Singapore (secondary / read-only replica region)
ssh ubuntu@<singapore-ip>
cd /opt/materialhub
docker stack deploy -c backend/deploy/docker-compose.ha.yml materialhub
```

### Failover Procedure (Mumbai Outage)

1. Cloudflare health checks automatically detect Mumbai unavailability.
2. All traffic is rerouted to Singapore within 2 minutes (2 failed health checks at 60s intervals).
3. If a full failover (promote Singapore replica to primary) is required:

```bash
# On Singapore PostgreSQL replica
pg_ctl promote -D /var/lib/postgresql/data

# Update Singapore backend .env
DATABASE_URL=postgresql+asyncpg://user:pass@postgres-primary:5432/materialhub

# Restart backend services
docker service update --force materialhub_backend
```

4. After Mumbai recovers, re-establish Mumbai as primary and re-sync.

---

## Monitoring

| Metric | Tool | Alert Threshold |
|--------|------|----------------|
| Replication lag | pg_stat_replication.write_lag | > 30s |
| Backend health | Cloudflare health check | 2 consecutive failures |
| Redis sentinel status | redis-cli SENTINEL masters | quorum < 2 |
| Nginx upstream failures | nginx error log | 5xx rate > 1% |
| Cross-region latency | Cloudflare Analytics | P99 > 500ms |

Recommended monitoring stack: Prometheus + Grafana with `postgres_exporter`, `redis_exporter`, and `nginx-prometheus-exporter` sidecars in each region's Docker Swarm.

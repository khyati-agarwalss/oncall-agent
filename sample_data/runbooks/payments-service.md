---
title: Payments Service Runbook
type: runbook
service: payments
---

## Payments Service — On-Call Runbook

### Overview
The payments service handles all payment processing via Stripe API. It runs as a Kubernetes deployment (`payments-api`) with 4 replicas behind an internal load balancer.

**Key resources:**
- K8s namespace: `production`
- Deployment: `payments-api`
- Database: `payments-db` (PostgreSQL 15, RDS)
- Queue: `payments-queue` (Redis)
- External dependency: Stripe API

---

### Common Issues

#### 1. High 5xx Error Rate

**Symptoms:** PagerDuty alert "payments-api 5xx rate > 5%"

**Diagnostic steps:**
1. Check pod status: `kubectl get pods -n production -l app=payments-api`
2. Check pod logs: `kubectl logs -n production -l app=payments-api --tail=100`
3. Check database connections: `SELECT count(*) FROM pg_stat_activity WHERE datname = 'payments';`
4. Check Grafana dashboard: payments-service > Error Rate panel

**Common causes:**
- **Database connection pool exhaustion:** If active connections are near max (50), the pool is saturated. Check for slow queries: `SELECT pid, now() - pg_stat_activity.query_start AS duration, query FROM pg_stat_activity WHERE state = 'active' AND datname = 'payments' ORDER BY duration DESC;`
- **Stripe API timeout:** Check Stripe status at status.stripe.com. If Stripe is down, enable the payment queue fallback: `kubectl set env deployment/payments-api STRIPE_QUEUE_MODE=true -n production`
- **Pod OOM:** Check `kubectl describe pod <pod-name> -n production` for OOMKilled. If so, increase memory limit or check for memory leaks.

**Rollback procedure:**
```bash
# Find the previous deployment revision
kubectl rollout history deployment/payments-api -n production

# Rollback to previous revision
kubectl rollout undo deployment/payments-api -n production

# Verify rollback
kubectl rollout status deployment/payments-api -n production
```

#### 2. Payment Processing Stuck

**Symptoms:** Orders in "payment_pending" state for > 5 minutes

**Diagnostic steps:**
1. Check the Redis queue length: `redis-cli -h payments-queue LLEN payment_jobs`
2. Check worker pods: `kubectl get pods -n production -l app=payments-worker`
3. Check for dead letter queue: `redis-cli -h payments-queue LLEN payment_jobs_dlq`

**Resolution:**
- If queue is growing but workers are running: workers may be stuck. Restart: `kubectl rollout restart deployment/payments-worker -n production`
- If workers are in CrashLoopBackOff: check logs for the error, likely a Stripe API change or database issue
- If DLQ has items: these are permanently failed payments. Review and retry: `python manage.py retry_dlq --limit 100`

#### 3. Database Connection Timeout

**Symptoms:** Logs show "connection pool exhausted" or "timeout waiting for connection"

**Immediate fix:**
1. Kill idle connections: `SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'payments' AND state = 'idle' AND query_start < now() - interval '10 minutes';`
2. If that doesn't help, check for long-running queries and kill them
3. As a last resort, restart pods: `kubectl rollout restart deployment/payments-api -n production`

**Long-term:** Ensure connection pool size (PG_POOL_SIZE env var) is appropriate for the number of replicas × max pool per pod ≤ database max_connections.

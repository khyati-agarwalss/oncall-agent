---
title: Payments Service Outage - Connection Pool Exhaustion
type: postmortem
service: payments
severity: P1
date: 2024-01-15
duration: 47 minutes
---

## Summary

The payments service experienced a complete outage lasting 47 minutes. All payment processing was halted, affecting approximately 12,000 transactions. The root cause was database connection pool exhaustion triggered by a slow query introduced in deploy v2.34.1.

## Impact

- Duration: 10:23 AM - 11:10 AM UTC
- 12,000 failed transactions
- Estimated revenue impact: $180,000
- 3,200 users saw error pages

## Timeline

- 10:15 - Deploy v2.34.1 rolled out to production (contained new invoice query)
- 10:23 - First PagerDuty alert: payments-api 5xx rate > 5%
- 10:25 - On-call engineer acknowledged alert, began investigation
- 10:30 - Identified connection pool saturation via Grafana dashboard (active connections: 50/50)
- 10:35 - Attempted to increase pool size to 100, but DB max_connections was 100
- 10:42 - Identified slow query in v2.34.1: full table scan on invoices table (missing index)
- 10:48 - Initiated rollback to v2.33.0
- 10:55 - Rollback complete, connection pool recovering
- 11:10 - All metrics back to normal, incident resolved

## Root Cause

The deploy v2.34.1 introduced a new query for the invoice summary feature:

```sql
SELECT * FROM invoices WHERE customer_id = ? AND status IN ('pending', 'overdue')
ORDER BY created_at DESC
```

This query was missing an index on `(customer_id, status, created_at)`. On the production dataset (4.2M rows), it performed a full table scan taking 8-12 seconds per query. Each long-running query held a database connection, and with 50 concurrent requests, the connection pool was exhausted within 8 minutes.

## Resolution

1. Immediate: Rolled back to v2.33.0
2. Follow-up: Added composite index `idx_invoices_customer_status_created` on (customer_id, status, created_at)
3. Re-deployed v2.34.1 with the index — query time dropped from 8s to 3ms

## Action Items

- [ ] Add query execution time monitoring to CI pipeline
- [ ] Set up connection pool utilization alerting (threshold: 80%)
- [ ] Require EXPLAIN ANALYZE for all new queries touching tables > 1M rows
- [ ] Add circuit breaker to payments service for DB connection timeouts

## Lessons Learned

The invoice query worked fine in staging (50K rows) but was catastrophic in production (4.2M rows). We need better production-like data in staging environments, or at minimum, mandatory query plans for large tables.

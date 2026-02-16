---
title: Auth Service Degradation - Redis Cluster Failover
type: postmortem
service: auth
severity: P2
date: 2024-03-02
duration: 23 minutes
---

## Summary

The authentication service experienced elevated latency (p99 from 50ms to 4.2s) for 23 minutes due to a Redis cluster failover. Session validation requests timed out, causing intermittent login failures for approximately 8% of users.

## Impact

- Duration: 3:15 PM - 3:38 PM UTC
- ~2,400 users experienced failed logins
- 8% error rate on /api/auth/validate endpoint
- Downstream services (payments, orders, notifications) saw elevated latency

## Timeline

- 3:12 - Redis primary node memory usage hit 95% (triggered by session cache growth)
- 3:15 - Redis initiated automatic failover to replica
- 3:15 - Auth service began logging Redis connection errors
- 3:17 - PagerDuty alert: auth-service p99 latency > 2s
- 3:20 - On-call identified Redis failover in CloudWatch metrics
- 3:22 - Verified new Redis primary was accepting writes
- 3:25 - Auth service connection pool still pointing to old primary
- 3:28 - Restarted auth service pods to force reconnection to new primary
- 3:32 - Latency recovering, error rate dropping
- 3:38 - All metrics nominal

## Root Cause

Two compounding issues:

1. **Session cache growth**: A bug in the session cleanup job (introduced 2 weeks prior) caused expired sessions to accumulate instead of being evicted. Redis memory grew from 4GB to 7.5GB over 2 weeks, eventually triggering OOM protection and failover.

2. **Stale connections**: The auth service's Redis client library (redis-py 4.x) did not automatically discover the new primary after failover. Connections to the old primary hung until TCP timeout (30s default).

## Resolution

1. Immediate: Rolling restart of auth service pods to reconnect to new Redis primary
2. Follow-up: Fixed session cleanup cron job (was silently failing due to a timezone bug)
3. Upgraded redis-py to 5.x which has built-in Sentinel/Cluster topology refresh
4. Added Redis memory usage alerting at 70% threshold

## Action Items

- [ ] Set up Redis memory alerts at 70% and 85% thresholds
- [ ] Add Redis cluster health to the service dashboard
- [ ] Configure TCP keepalive on Redis connections (detect dead connections faster)
- [ ] Add integration test for session cleanup job
- [ ] Document Redis failover runbook for on-call team

## Lessons Learned

Silent cron job failures are insidious — the cleanup job had been failing for 2 weeks with no alerts. We need structured logging and alerting for all scheduled tasks, not just API endpoints.

---
title: Auth Service Runbook
type: runbook
service: auth
---

## Auth Service — On-Call Runbook

### Overview
The auth service handles authentication (login/signup) and session management. Sessions are stored in Redis. JWTs are issued for API authentication.

**Key resources:**
- K8s deployment: `auth-api` (3 replicas)
- Database: `auth-db` (PostgreSQL 15, RDS)
- Session store: `auth-redis` (ElastiCache Redis cluster)
- External dependencies: Google OAuth, GitHub OAuth

---

### Common Issues

#### 1. Login Failures / Elevated Latency

**Symptoms:** PagerDuty alert "auth-service p99 > 2s" or "auth-service error rate > 3%"

**Diagnostic steps:**
1. Check pod status: `kubectl get pods -n production -l app=auth-api`
2. Check Redis connectivity: `redis-cli -h auth-redis ping`
3. If Redis returns error, check Redis cluster status in AWS ElastiCache console
4. Check if the issue is OAuth-provider-specific: filter logs by `provider=google` vs `provider=github`

**Common causes:**
- **Redis failover:** If Redis recently failed over, auth pods may have stale connections. Fix: `kubectl rollout restart deployment/auth-api -n production`
- **OAuth provider down:** Check Google/GitHub status pages. If provider is down, users can still use email/password login.
- **Session cache bloat:** Check Redis memory: `redis-cli -h auth-redis INFO memory`. If used_memory is > 70% of maxmemory, expired sessions may not be cleaning up. Check the cleanup cron: `kubectl get cronjob session-cleanup -n production`

#### 2. JWT Validation Errors Across Services

**Symptoms:** Multiple services reporting 401 errors, users randomly logged out

**Diagnostic steps:**
1. Check if JWT signing key was recently rotated: `kubectl get secret jwt-signing-key -n production -o yaml`
2. Check key creation timestamp — if it was just rotated, other services may have cached the old public key
3. Verify key propagation: `curl -s http://auth-api.production/api/.well-known/jwks.json | jq .`

**Resolution:**
- If key was intentionally rotated: restart all downstream services to pick up new key
- If key was accidentally changed: restore from backup: `kubectl rollout undo deployment/auth-api -n production`

#### 3. Session Cleanup Job Failing

**Symptoms:** Redis memory growing steadily, no alerts from cleanup job

**Diagnostic steps:**
1. Check cron job status: `kubectl get cronjob session-cleanup -n production`
2. Check last job run: `kubectl get jobs -n production | grep session-cleanup`
3. Check job logs: `kubectl logs job/session-cleanup-<timestamp> -n production`

**Common causes:**
- Timezone mismatch causing the job to skip runs
- Redis connection timeout during cleanup (increase timeout in job config)
- Job pod OOM during cleanup of large session sets (increase memory limit)

**Manual cleanup:**
```bash
# Count expired sessions
redis-cli -h auth-redis EVAL "return #redis.call('keys', 'session:expired:*')" 0

# Delete expired sessions (careful in production!)
redis-cli -h auth-redis EVAL "local keys = redis.call('keys', 'session:expired:*'); for i,k in ipairs(keys) do redis.call('del', k) end; return #keys" 0
```

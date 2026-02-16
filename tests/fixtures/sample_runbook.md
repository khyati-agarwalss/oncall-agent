---
title: Test Service Runbook
type: runbook
service: test-service
---

## Common Issues

### High Latency

1. Check pod status: `kubectl get pods -l app=test-service`
2. Check database connections
3. Restart if needed: `kubectl rollout restart deployment/test-service`

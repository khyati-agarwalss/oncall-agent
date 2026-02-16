---
title: Order Service Crash Loop - OOM Kill
type: postmortem
service: orders
severity: P1
date: 2024-05-20
duration: 35 minutes
---

## Summary

The order service entered a crash loop due to OOM (Out of Memory) kills. Kubernetes repeatedly restarted the pods, but they crashed within 2-3 minutes each time. The root cause was an unbounded in-memory cache for product catalog data that grew beyond the pod's 512MB memory limit.

## Impact

- Duration: 2:40 PM - 3:15 PM UTC
- All order creation and order status queries failed
- ~5,000 orders stuck in "processing" state
- Customer support received 340 tickets

## Timeline

- 2:35 - Marketing launched flash sale, traffic 4x normal
- 2:40 - First OOM kill on order-service pod (observed in K8s events)
- 2:41 - K8s restarts pod, pod crashes again within 2 minutes
- 2:43 - PagerDuty alert: order-service pods in CrashLoopBackOff
- 2:45 - On-call checks `kubectl describe pod` — sees OOMKilled reason
- 2:50 - Checks memory usage: pod consuming 510MB/512MB limit before crash
- 2:55 - Identifies product catalog cache as the memory hog via heap dump
- 3:00 - Applies emergency patch: increase memory limit to 1GB via `kubectl edit deployment`
- 3:05 - Pods stabilize but still growing memory
- 3:10 - Deploys hotfix: adds LRU eviction policy to product cache (max 10,000 items)
- 3:15 - Memory stable at ~280MB, all orders processing normally

## Root Cause

The order service cached product catalog entries in a Python dictionary for fast lookups. The cache had no eviction policy — every unique product viewed was cached forever. During the flash sale, 50,000+ products were queried rapidly, growing the cache to 500MB+.

```python
# The problematic code
_product_cache = {}  # No size limit!

async def get_product(product_id: str) -> Product:
    if product_id not in _product_cache:
        _product_cache[product_id] = await fetch_from_db(product_id)
    return _product_cache[product_id]
```

## Resolution

1. Immediate: Increased pod memory limit to 1GB as a stopgap
2. Hotfix: Replaced unbounded dict with `functools.lru_cache(maxsize=10000)`
3. Follow-up: Moved product cache to Redis (shared across pods, survives restarts)
4. Set Kubernetes resource requests/limits appropriately based on load testing

## Action Items

- [ ] Audit all in-memory caches across services for eviction policies
- [ ] Add memory usage alerting at 80% of pod limit
- [ ] Set up Vertical Pod Autoscaler recommendations
- [ ] Load test flash sale scenario in staging
- [ ] Add OOM kill count to service dashboard

## Lessons Learned

Unbounded caches are time bombs. They work fine at low scale and explode under load. Every in-memory cache needs a max size and eviction policy. Use Redis for caches that need to be shared or survive restarts.

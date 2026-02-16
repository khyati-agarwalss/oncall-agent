---
title: Test Postmortem
type: postmortem
service: test-service
severity: P2
date: 2024-06-01
---

## Summary

This is a test postmortem for unit testing the ingestion pipeline.

## Root Cause

A misconfigured timeout caused cascading failures.

## Resolution

Increased the timeout from 5s to 30s and added circuit breakers.

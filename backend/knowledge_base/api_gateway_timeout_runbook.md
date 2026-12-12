# Runbook: API Gateway 502/504 Upstream Timeout & Thread Pool Saturation

## Symptoms
- `GatewayFilter` returning HTTP 502 Bad Gateway or 504 Gateway Timeout on downstream microservice routes.
- Upstream service latencies jumping above 5000ms under burst traffic.

## Root Cause
Downstream service thread pools saturated due to missing request timeouts, slow external webhooks, or unindexed database queries, causing upstream API Gateway connections to pile up.

## Remediation Steps
1. Enforce strict connect/read timeouts (`connectTimeout=1000ms`, `responseTimeout=3000ms`) on gateway routes.
2. Enable Resilience4j circuit breakers and bulkhead isolation per downstream route.
3. Scale horizontal pod replicas or add Redis response caching on high-read endpoints.

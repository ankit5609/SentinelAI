# Runbook: Redis ConnectionRefusedError & Session Store Circuit Breaker

## Symptoms
- `RedisClient: Command timeout on key session:<uuid>` exceeding 2000ms.
- `ConnectionRefusedError: Error 111 connecting to <IP>:6379. Connection refused.`
- `GatewayFilter: CircuitBreaker OPEN for redis-session-store fallback triggered`.

## Root Cause
The Redis primary node restarted, hit `maxmemory` eviction limits, or became unreachable due to network policy / security group changes or exhausted file descriptors (`maxclients`). Upstream API gateways trip their circuit breakers to protect thread pools from blocking on socket timeouts.

## Remediation Steps
1. Verify Redis container/pod health, readiness probe, and port 6379 reachability from the application namespace.
2. Check Redis memory usage (`INFO memory`) and ensure `maxmemory-policy allkeys-lru` is configured for cache workloads.
3. Inspect `maxclients` and OS `ulimit -n` to rule out connection descriptor exhaustion.
4. Validate client connection pool timeouts and exponential backoff retry policies before resetting the circuit breaker.

## Verification Commands
- `redis-cli -h <host> -p 6379 ping`
- `redis-cli INFO stats | grep -E "rejected_connections|evicted_keys"`

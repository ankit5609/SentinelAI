# Runbook: PostgreSQL Deadlock & HikariCP Connection Pool Exhaustion

## Symptoms
- `HikariPool: Connection acquire timeout after 3000ms` with `active=20/20` and rising pending threads.
- `ERROR: deadlock detected while waiting for ShareLock on transaction`.
- `CannotAcquireLockException` causing payment or order rollbacks.

## Root Cause
Concurrent transactions acquire row-level locks (`FOR UPDATE` or `ShareLock`) in inconsistent orders, forming a circular wait graph. Long-held transactions also starve the HikariCP connection pool, causing cascading HTTP timeouts across upstream services.

## Remediation Steps
1. Enforce deterministic lock acquisition ordering across all multi-row updates (always lock primary keys in ascending order).
2. Keep `@Transactional` scopes strictly around database writes; move external HTTP/Stripe/LLM calls outside transaction boundaries.
3. Inspect `pg_stat_activity` and `pg_locks` to identify blocking PIDs and terminate stuck idle-in-transaction sessions.
4. Configure `spring.datasource.hikari.leak-detection-threshold=2000` and `statement_timeout=5000ms`.

## Verification Commands
- `SELECT pid, state, wait_event_type, query FROM pg_stat_activity WHERE state != 'idle';`
- `SELECT blocked_locks.pid AS blocked_pid, blocking_locks.pid AS blocking_pid FROM pg_locks blocked_locks JOIN pg_locks blocking_locks ON blocking_locks.locktype = blocked_locks.locktype WHERE NOT blocked_locks.granted;`

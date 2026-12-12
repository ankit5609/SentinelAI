# Runbook: Kafka Consumer Group Rebalance Storm & CommitFailedException

## Symptoms
- `KafkaConsumer: Heartbeat thread failed to send poll within max.poll.interval.ms=30000`.
- `KafkaGroupCoordinator: Member kicked out of consumer group`.
- `CommitFailedException: Offset commit cannot be completed since group rebalanced`.

## Root Cause
Individual message processing (e.g., slow downstream DB call or synchronous ML inference) took longer than `max.poll.interval.ms`. The Kafka broker assumed the consumer was dead, evicted it from the group, and triggered a rebalance storm across all partitions, invalidating in-flight offset commits.

## Remediation Steps
1. Reduce `max.poll.records` (e.g., from 500 to 50) or increase `max.poll.interval.ms` to match worst-case batch processing latency.
2. Decouple heavy inference/I/O from the poll loop using a bounded async worker pool or pause/resume partition consumption.
3. Enable `CooperativeStickyAssignor` (`partition.assignment.strategy`) to minimize stop-the-world partition revocations during rebalances.
4. Implement idempotent consumer deduplication (keyed by event ID) to handle at-least-once redelivery safely after rebalances.

## Verification Commands
- `kafka-consumer-groups.sh --bootstrap-server <broker>:9092 --describe --group billing-workers`

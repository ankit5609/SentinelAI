# Runbook: JVM OutOfMemoryError & Container OOMKilled (Exit Code 137)

## Symptoms
- `java.lang.OutOfMemoryError: Java heap space` in application worker logs.
- `GC pause time` exceeding 500ms with heap utilization above 90%.
- Kubernetes `PodMonitor` or `Kubelet` reporting `OOMKilled` with `exit_code=137`.

## Root Cause
Application memory demand exceeded container cgroup memory limits (`memory_limit=512Mi`) or unbounded batch loading caused the JVM heap to exhaust before Garbage Collection could reclaim objects. Often triggered by missing `@Transactional(readOnly = true)` scoping, unpaginated database queries, or uncalibrated `-XX:MaxRAMPercentage`.

## Remediation Steps
1. Enable `-XX:+UseContainerSupport -XX:MaxRAMPercentage=75.0` on the JVM startup flags so heap scales safely inside Kubernetes memory limits.
2. Refactor `BatchLoader` / heavy endpoints to use streaming pagination or chunked batching (`page_size <= 500`).
3. Capture a heap dump via `-XX:+HeapDumpOnOutOfMemoryError` and inspect retained object dominators in Eclipse MAT.
4. Increase Kubernetes pod memory `limits.memory` temporarily only after verifying there is no monotonic memory leak.

## Verification Commands
- `kubectl describe pod <pod-name> -n prod | grep -A 5 "Last State"`
- `kubectl top pod <pod-name> -n prod`

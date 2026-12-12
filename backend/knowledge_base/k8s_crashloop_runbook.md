# Runbook: Kubernetes Pod CrashLoopBackOff & Liveness Probe Failures

## Symptoms
- `Kubelet: Liveness probe failed` with HTTP status code 503 or connection timeout.
- `ContainerRuntime: Container crashed with exit_code=1` and increasing `restart_count`.
- `Scheduler: Back-off restarting failed container ... CrashLoopBackOff`.

## Root Cause
Application container fails to pass startup/liveness probes within `initialDelaySeconds`, crashes on startup due to missing environment secrets/ConfigMaps, or deadlocks under load causing kubelet to repeatedly kill and restart the container with exponential backoff.

## Remediation Steps
1. Inspect previous terminated container logs (`kubectl logs <pod> --previous`) to capture the exact startup exception or stack trace.
2. Check pod events via `kubectl describe pod <pod>` for `FailedScheduling`, `ImagePullBackOff`, or probe timeout thresholds.
3. Add a separate `startupProbe` with sufficient `failureThreshold` for slow-booting ML/JVM services so `livenessProbe` does not prematurely kill initializing pods.
4. Verify referenced Secrets, ConfigMaps, and downstream database dependencies are mounted and reachable.

## Verification Commands
- `kubectl logs <pod-name> -n prod --previous --tail=100`
- `kubectl get events -n prod --sort-by='.lastTimestamp'`

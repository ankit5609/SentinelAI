# Runbook: TLS Handshake Failure & Expired Ingress Certificate

## Symptoms
- `SSLHandshakeException: PKIX path building failed` or `certificate has expired`.
- External clients and internal webhook callbacks failing TLS verification.

## Root Cause
Automated cert-manager ACME renewal failed due to DNS/HTTP-01 challenge misconfiguration or stale truststore mounted in JVM containers.

## Remediation Steps
1. Inspect certificate expiry using `kubectl get certificate -A` and `openssl s_client -connect <host>:443`.
2. Verify cert-manager issuer logs and trigger manual renewal if DNS propagation stalled.
3. Reload container truststore / restart ingress controller pods after secret rotation.

# Runbook: Blue Gene/L Kernel Storage, CIOD & Application I/O Failures (RAS APP / KERNSTOR)

## Symptoms
- `RAS APP FATAL ciod: failed to read message prefix on control stream` or `Error loading <path>: invalid or missing program image`.
- `RAS KERNEL FATAL Lustre mount FAILED` or `BGLOCKLESS` / `KERNSTOR` storage I/O interrupt.
- `RAS APP FATAL ciod: Received signal 11` (SIGSEGV) or `signal 6` (SIGABRT) across compute workers.

## Root Cause
Control I/O daemon (`ciod`) lost socket connectivity to the I/O node, Lustre parallel filesystem mounts timed out under metadata contention, or an application binary crashed with a segmentation fault due to corrupted MPI buffers or missing shared objects.

## Remediation Steps
1. Verify I/O node network bridge (`eth0`/tree network) and `ciod` daemon status on the target midplane.
2. Check Lustre MDS/OSS server health and remount stalled parallel filesystem targets on affected I/O nodes.
3. Validate binary path permissions, ELF headers, and core dumps for jobs terminating with `signal 11` or `invalid program image`.
4. Re-submit the batch job with reduced I/O concurrency or checkpoint recovery enabled.

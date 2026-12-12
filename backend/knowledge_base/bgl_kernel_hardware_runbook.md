# Runbook: Blue Gene/L Kernel TLB, Parity & Machine Check Interrupts (RAS KERNEL)

## Symptoms
- `RAS KERNEL FATAL data TLB error interrupt` or `instruction TLB error interrupt`.
- `RAS KERNEL FATAL machine check: ...` or `L3 major internal error`.
- `RAS KERNEL FATAL ddr: ...` or uncorrectable ECC / parity errors on compute node `R<rack>-M<midplane>-N<node>`.

## Root Cause
Hardware memory bit-flips, Translation Lookaside Buffer (TLB) page-table faults under heavy HPC memory pressure, or faulty DDR/L3 cache banks on specific Blue Gene/L compute nodes triggered fatal kernel traps.

## Remediation Steps
1. Isolate and drain the affected compute node (`R<rack>-M<midplane>-N<node>`) from the job scheduler queue to prevent cascading MPI job failures.
2. Inspect hardware ECC counters and Machine Check Exception (MCE) registers on the failing midplane card.
3. Reseat or replace the faulty compute node card if uncorrectable DDR/L3 parity errors persist after a warm reboot.
4. Reschedule impacted batch jobs onto healthy compute partitions and verify cluster stability.

# Runbook: HDFS DataNode Block Corruption & ChecksumException

## Symptoms
- `IOException in DataXceiver` while streaming block `blk_<id>`.
- `ChecksumException: Checksum error at blk_<id>` showing expected vs actual CRC mismatch.
- `FSNamesystem: Block blk_<id> marked corrupt on datanode`.

## Root Cause
Silent disk sector corruption, faulty NIC/cable packet corruption during `DataXceiver` block replication, or sudden DataNode power loss caused a mismatch between the block payload and its stored `.meta` CRC32C checksum file.

## Remediation Steps
1. Run `hdfs fsck / -files -blocks -locations` targeting the affected block ID to verify remaining healthy replicas.
2. If healthy replicas exist (`replication >= 2`), allow NameNode replication monitor to automatically replicate from a healthy DataNode and purge the corrupt replica.
3. Decommission and run `smartctl` / badblocks hardware diagnostics on the DataNode disk reporting repeated `ChecksumException`.
4. Only if all replicas are corrupt, restore the affected partition from upstream snapshot or quarantine via `hdfs fsck -move`.

## Verification Commands
- `hdfs fsck -blockId blk_<id>`
- `hdfs dfsadmin -report`

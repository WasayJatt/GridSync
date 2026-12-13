# Fault tolerance

PeerMonitor tracks heartbeats and marks a peer SUSPECTED_UNAVAILABLE when its last heartbeat exceeds the configured timeout. A later heartbeat restores HEALTHY status. A timeout does not prove a process crashed and may also be caused by a network partition or delay.

reconcile_transaction_records compares local and remote transaction snapshots. The higher version is selected. Identical equal-version records are marked IDENTICAL. Different equal-version records are returned as CONFLICT and are not automatically overwritten. This helper is a recovery aid, not a distributed consensus protocol.

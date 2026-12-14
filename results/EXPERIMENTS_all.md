# GridSync experiment results

Generated 2026-12-14T22:54:42 · duration 30.0s · repeats 2 · tick 2.0s

## 8.1 Node scaling

| nodes | transactions/run | committed/run | coord median ms | msgs per txn | rpc failures |
|---|---|---|---|---|---|
| 1 | 0 | 0 | 0.000 | 0.000 | 0 |
| 2 | 12 | 12 | 191.982 | 3.083 | 0 |
| 4 | 10 | 10 | 209.392 | 7.100 | 0 |

With one node there are no peers, so no transaction can be formed (NO_OFFERS).

## 8.3 Communication latency (4 nodes)

| method | p50 ms | p95 ms |
|---|---|---|
| CoordinationTransaction | 207.697 | 240.401 |
| ElectricalValidation | 161.514 | 191.390 |
| Heartbeat | 9.938 | 22.642 |
| ListTransactions | 2.900 | 22.572 |
| NotifyOutcome | 9.402 | 12.241 |
| Reconciliation | 3.402 | 24.173 |
| RequestEnergy | 7.657 | 14.722 |
| ScenarioPlanning | 10.524 | 5668.210 |
| SubmitProposal | 6.947 | 8.973 |

## 8.4 Energy coordination under shortage scenarios

| demand x | negotiations | committed | validation failed | adjusted | no offers | coverage % |
|---|---|---|---|---|---|---|
| 0.900 | 9 | 8 | 0 | 1 | 1 | 94.277 |
| 1.000 | 11 | 10 | 0 | 0 | 1 | 90.966 |
| 1.100 | 18 | 11 | 0 | 0 | 2 | 42.298 |
| 1.200 | 31.500 | 6 | 0 | 0 | 22 | 12.300 |

## 8.5 Fault tolerance (RWP crash + restart, then 30% message loss at LHR; demand x1.05)

| detection_mean_s | detection_max_s | recovery_mean_s | reconciliation_mean_ms | snapshots_recovered | conflicts | negotiations | committed | loss_window_negotiations | loss_window_committed | injected_drops | rpc_retries | stuck_non_terminal | replica_consistency_pct |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 3.590 | 3.612 | 1.113 | 12.830 | 0 | 0 | 30 | 22 | 7 | 7 | 24.000 | 16.500 | 0 | 95.698 |

Detection time is bounded by the heartbeat timeout; a timeout is suspected unavailability, not proof of failure.

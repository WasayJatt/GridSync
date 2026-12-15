# GridSync experiment results

Generated 2026-12-14T22:08:52 · duration 30.0s · repeats 1 · tick 2.0s

## 8.5 Fault tolerance (RWP crash + restart, then 30% message loss at LHR)

| detection_mean_s | detection_max_s | recovery_mean_s | reconciliation_mean_ms | snapshots_recovered | conflicts | negotiations | committed | loss_window_negotiations | loss_window_committed | injected_drops | rpc_retries | stuck_non_terminal |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 3.504 | 3.509 | 1.778 | 18.020 | 0 | 0 | 10 | 8 | 4 | 4 | 7.000 | 4.000 | 0 |

Detection time is bounded by the heartbeat timeout; a timeout is suspected unavailability, not proof of failure.

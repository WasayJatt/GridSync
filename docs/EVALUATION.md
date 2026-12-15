# Evaluation

Measured on one Windows machine (8 cores, Intel, Python 3.13). Raw data and the full
tables are in [results/](../results/): `EXPERIMENTS_all.md`, the experiment CSVs and
`parallel_benchmark.csv`. Reproduce with:

```powershell
python scripts/experiments.py all --repeats 2
python scripts/run_parallel_benchmark.py
```

## Node scaling (§8.1)

| nodes | transactions/run | median coordination | messages/transaction |
|---|---|---|---|
| 1 | 0 (no peers to ask) | – | – |
| 2 | 12 | 192 ms | 3.1 |
| 4 | 10 | 209 ms | 7.1 |

No RPC failures or timeouts.

## Communication latency (§8.3, 4 nodes, p50)

RequestEnergy 7.7 ms · SubmitProposal 6.9 ms · NotifyOutcome 9.4 ms · Heartbeat 9.9 ms ·
power-flow validation 162 ms · whole transaction 208 ms.

## Coordination under shortage (§8.4)

| demand × | negotiations | committed | coverage |
|---|---|---|---|
| 0.9 | 9 | 8 | 94 % |
| 1.0 | 11 | 10 | 91 % |
| 1.1 | 18 | 11 | 42 % |
| 1.2 | 31.5 | 6 | 12 % |

At ×1.2 most negotiations end with no offers: no region has spare capacity.

## Fault tolerance (§8.5)

RWP is killed and restarted, then LHR drops 30 % of incoming messages (demand ×1.05).

- Failure detection 3.6 s (bounded by the 4 s heartbeat timeout; this is suspicion, not proof of failure)
- Recovery after restart 1.1 s; reconciliation 13 ms; 0 conflicts
- During message loss, 7 of 7 transactions still committed (retries + deduplication)
- 0 stuck transactions; replica consistency 95.7 %. The gap is a transaction committing
  at the moment the whole cluster is shut down; anti-entropy repairs it on next start.

## Parallel processing (§8.2)

| workload | sequential | 2 workers | 4 workers | 8 workers |
|---|---|---|---|---|
| scenario sweep (100) | 1.59 s | 1.55× | 1.84× | 2.05× |
| N-1 contingency (50) | 9.46 s | 1.84× | 2.15× | 2.50× |

Speedups use a warm process pool; parallel and sequential results are identical. With a cold
pool (process start-up and the pandapower import counted) speedup is only about 1.0–1.2×,
which is why each node warms its pool at start-up.

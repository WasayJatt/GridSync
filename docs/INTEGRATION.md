# Implementation and integration guide

## Status against the proposal deliverables (§9)

| # | Deliverable | Where |
|---|---|---|
| 1 | Four independent regional nodes | `nodes/runtime.py`, `python -m gridsync.nodes`, `scripts/run_cluster.py`, `docker-compose.yml` |
| 2 | gRPC peer-to-peer communication | `proto/gridsync.proto`, `networking/` |
| 3 | Decentralized coordination engine | `coordination/orchestrator.py`, `provider.py`, `engine.py` |
| 4 | Shared pandapower network model | `electrical/`, `config/network.json` |
| 5 | Parallel processing module | `parallel/`; node process pools; `scripts/run_parallel_benchmark.py` |
| 6 | Fault tolerance mechanisms | heartbeats, timeouts, dedup, versioning, SQLite, reconciliation, anti-entropy, fault injection |
| 7 | Monitoring dashboard | `monitoring/api.py`, `dashboard/` |
| 8 | Performance evaluation | `scripts/experiments.py`, `results/`, [EVALUATION.md](EVALUATION.md) |
| 9 | Technical documentation | `README.md`, `docs/` |
| 10 | Demonstration | `scripts/demo.py` |

## Extending the system

- **New RPC or field.** Edit the proto (additive only), run `python scripts/gen_proto.py`, convert in `networking/convert.py`, handle it in `networking/server.py`, and implement it in `RegionalNode`.
- **Different allocation strategy.** Replace `allocate_offers`. `CoordinationService` keeps the commit gate unchanged.
- **Richer electrical model.** Extend `build_net` and `validate_plan`. Keep the function pure so it can run in the process pool.
- **More regions.** Add entries to `config/regions.json` and buses or lines to `config/network.json`. No code changes are needed.

## Verification

```bash
pip install -e ".[dev]"
ruff check src scripts tests
python scripts/gen_proto.py --check
pytest -q                                  # unit + 4-node gRPC integration
python scripts/run_cluster.py --fresh --tick 3 --duration 30
cd dashboard && npm ci && npm run typecheck && npm run build
docker compose up --build
```

Run benchmarks and experiments on the target hardware. Report the measured medians, process counts, workload sizes and hardware; do not present expected speedup as a measured result.

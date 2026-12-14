# GridSync

A decentralized distributed smart-grid management simulation for the Parallel & Distributed Computing course (Bahria University).

Four independent regional node processes (Islamabad, Rawalpindi, Lahore, Karachi) detect shortages, negotiate energy support peer-to-peer over gRPC, validate every proposed plan against a shared pandapower network model, evaluate operating scenarios in parallel, tolerate node failures, and expose read-only monitoring APIs that a Next.js dashboard combines into one cluster view.

> Academic software simulation only. It does not control physical electricity infrastructure or represent actual electricity transfers between Pakistani cities.

## Quick start

### Option A: processes on one machine (Windows PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

python scripts/run_cluster.py --fresh --tick 3      # 4 nodes; 3 s per simulated hour
```

In a second terminal, start the dashboard:

```powershell
cd dashboard
npm install
npm run dev                                         # http://localhost:3000
```

### Option B: Docker Compose

```bash
docker compose up --build                           # dashboard http://localhost:3000
```

### Scripted demonstration

```powershell
python scripts/demo.py                              # negotiation, validation, crash, recovery
```

## What happens at run time

1. Each node advances a shared simulation clock: interval = start_hour + ⌊(now − epoch) / tick⌋. It updates demand, solar and wind profiles and dispatches its battery.
2. **Shortage detection.** If the next interval's deficit exceeds what the local battery can cover, the node first evaluates candidate support levels in parallel (loss-of-load probability under forecast uncertainty), then starts a negotiation.
3. **Negotiation (proposal §6.3).** `RequestEnergy` goes to healthy peers, which return offers. The requester builds an allocation and sends `SubmitProposal`. Each provider places a capacity hold and confirms. The plan is validated with pandapower in a process pool. `CoordinationService` commits only when every participant has confirmed and validation passes. `NotifyOutcome` then tells providers to apply the export or release the hold.
4. **Adjustment.** If validation fails (for example, the long LHR–KHI line is overloaded), alternative provider sets are validated in parallel and the best feasible plan is negotiated again.
5. **Fault tolerance.**
   - Heartbeats detect suspected-unavailable peers, which are left out of new transactions.
   - A restarted node recovers its saved state and aborts its own in-flight transactions.
   - Peers reconcile versioned transaction snapshots on reconnection, and every 10 s as anti-entropy.

## Repository structure

```text
GridSync/
├── config/              regions.json (nodes, batteries, renewables), network.json (lines, limits)
├── proto/               gridsync.proto (gRPC contract)
├── src/gridsync/
│   ├── nodes/           config, battery (§6.2), grid model (§6.1), runtime, __main__
│   ├── networking/      grpc.aio server/client, dedup, Lamport clock, metrics, fault injection
│   ├── coordination/    allocator, transaction lifecycle, orchestrator (requester), provider policy
│   ├── electrical/      pandapower network + plan validation + N-1 contingencies
│   ├── parallel/        scenario sweep, planner, contingency workload, benchmark helpers
│   ├── fault_tolerance/ heartbeat monitor, snapshot reconciliation
│   ├── storage/         per-node SQLite (WAL, versioned transactions, metrics, history)
│   └── monitoring/      read-only FastAPI (+ Server-Sent Events)
├── dashboard/           Next.js + React Flow + Plotly cluster monitor
├── scripts/             run_cluster, demo, experiments, benchmark, gen_proto
├── tests/               unit + 4-node gRPC integration tests
├── results/             benchmark and experiment outputs
└── docs/                architecture, interfaces, integration, evaluation
```

## Commands

| Task | Command |
|---|---|
| Run tests (unit + 4-node integration) | `pytest -q` |
| Lint | `ruff check src scripts tests` |
| Regenerate gRPC stubs | `python scripts/gen_proto.py` |
| Run a subset of nodes (scaling) | `python scripts/run_cluster.py --nodes ISB,LHR` |
| Stress demand | `python scripts/run_cluster.py --demand-scale 1.2` |
| One node by hand | `python -m gridsync.nodes --id ISB` |
| Parallel benchmark (§8.2) | `python scripts/run_parallel_benchmark.py --workers 1,2,4,8 --store data/ISB.sqlite3` |
| Experiments (§8.1, 8.3–8.5) | `python scripts/experiments.py all --duration 30 --repeats 2` |
| Inject faults into a running node | write `data/faults/LHR.json` with `{"drop_rate": 0.3}` or `{"blocked_peers": ["RWP"]}`, and delete it to clear |

Each node serves its monitoring API on its `api_port` (8001–8004): `/health`, `/api/v1/{summary,nodes,history,transactions,peers,events,validations,metrics,topology,node,stream}`.

## Multi-computer deployment

Run one node per machine and point the peers at each other's addresses without editing the config:

```powershell
$env:GRIDSYNC_HOST_ISB="192.168.1.10"; $env:GRIDSYNC_HOST_RWP="192.168.1.11"
$env:GRIDSYNC_HOST_LHR="192.168.1.12"; $env:GRIDSYNC_HOST_KHI="192.168.1.13"
$env:GRIDSYNC_EPOCH="1765670400"      # same value on every machine; clocks must be NTP-synced
python -m gridsync.nodes --id ISB
```

Open the gRPC port (50051–50054) and API port (8001–8004) in the firewall. Set `NEXT_PUBLIC_GRID_NODES` for the dashboard, e.g. `ISB=http://192.168.1.10:8001,...`.

## Configuration (environment)

| Variable | Purpose | Default |
|---|---|---|
| `GRIDSYNC_CONFIG` / `GRIDSYNC_NETWORK_CONFIG` | config files | `config/regions.json`, `config/network.json` |
| `GRIDSYNC_TICK_SECONDS` | wall seconds per simulated hour | 5 |
| `GRIDSYNC_EPOCH` | shared simulation epoch (unix s) | midnight UTC |
| `GRIDSYNC_HOST_<ID>` | peer host override | config value |
| `GRIDSYNC_BIND` | gRPC/API bind address | 0.0.0.0 |
| `GRIDSYNC_WORKERS` | process-pool size per node | 2 |
| `GRIDSYNC_DEMAND_SCALE` | demand multiplier for scenarios | 1.0 |
| `GRIDSYNC_PLAN_REQUESTS` | parallel support planning on/off | 1 |
| `GRIDSYNC_ANTI_ENTROPY_SECONDS` | periodic reconciliation | 10 |
| `GRIDSYNC_FAULTS` / `GRIDSYNC_FAULTS_DIR` | fault injection | off / `data/faults` |
| `GRIDSYNC_LOG_FORMAT` | `json` or `text` | json |
| `NEXT_PUBLIC_GRID_NODES` | dashboard node API list | localhost 8001–8004 |

## Engineering conventions and limitations

1. Power is MW, stored battery energy is MWh, and time intervals are hours.
2. Offers respect provider reserves; allocations never exceed the request; capacity holds prevent double-offering.
3. Negotiation with participant confirmations is **not** a formal consensus protocol such as Raft or Paxos. Under arbitrary partitions, agreement is not guaranteed. Versioned snapshots plus reconciliation repair divergence, and equal-version conflicts are surfaced rather than overwritten.
4. A heartbeat timeout means **suspected** unavailability, not proof that a process crashed.
5. Electrical validation is a shared logical model (one 220 kV bus per region, short-line model). It is not a distributed power-flow solver and does not model real network parameters.
6. asyncio and grpc.aio handle I/O; CPU-bound power flows and scenario sweeps run in process pools started with `spawn` (fork-safe with gRPC).
7. Parallel execution is not automatically faster. Measured results are in `results/` and docs/EVALUATION.md, including cases where it is slower.
8. Never commit secrets, virtual environments, node_modules, build output or local databases.

## Team

| Member | Area |
|---|---|
| Hamna Amin | Fault tolerance, storage and dashboard |
| Abdul Wasay Ali Khaled | Decentralized coordination and parallel computing |
| Ali Shoaib | Distributed networking and node architecture |
| Atif Shabbir | Electrical simulation and grid modelling |

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/INTERFACES.md](docs/INTERFACES.md), [docs/INTEGRATION.md](docs/INTEGRATION.md) and [docs/EVALUATION.md](docs/EVALUATION.md).

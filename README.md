# GridSync

A decentralized distributed smart-grid management simulation.

Academic software simulation only. It does not control physical electricity infrastructure or represent actual electricity transfers between Pakistani cities.

## Architecture

- Four configurable independent regional node processes.
- Peer-to-peer gRPC communication using Protocol Buffers.
- Static peer configuration initially.
- Decentralized request, offer, proposal, participant confirmation and validation workflow.
- One shared logical electrical network model for validating proposed operating plans.
- Multiprocessing for independent CPU-intensive operating-scenario evaluation.
- Per-node SQLite persistence for regional state, transactions, peer observations and audit events.
- Heartbeat timeout monitoring with explicit suspected-unavailable status and recovery on a later heartbeat.
- FastAPI read-only monitoring API and Next.js dashboard.
- Direct process execution first, Docker after integration.

## Repository structure

```text
GridSync/
├── config/
├── dashboard/
├── docs/
├── proto/
├── scripts/
├── src/gridsync/
│   ├── coordination/
│   ├── electrical/
│   ├── fault_tolerance/
│   ├── monitoring/
│   ├── networking/
│   ├── nodes/
│   ├── parallel/
│   └── storage/
├── tests/
└── pyproject.toml
```

## Backend setup (Windows PowerShell)

Requires Python 3.12.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

If activation is blocked:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

Run the checks and core demos:

```powershell
pytest
python scripts/run_coordination_demo.py
python scripts/run_parallel_benchmark.py
```

## Start the monitoring API

From the repository root, with the virtual environment activated:

```powershell
$env:GRIDSYNC_DB_PATH = "data/ISB.sqlite3"
python -m uvicorn gridsync.monitoring.api:app --reload --port 8000
```

The API is read-only. Regional node processes write their own telemetry and transaction state through the local SQLite store. Use a separate database file for every regional node, not one shared SQLite file across machines.

Useful endpoints:

- GET /health
- GET /api/v1/summary
- GET /api/v1/nodes
- GET /api/v1/transactions
- GET /api/v1/peers
- GET /api/v1/events

## Start the dashboard

In a second terminal:

```powershell
cd dashboard
npm install
$env:NEXT_PUBLIC_GRID_API_URL = "http://127.0.0.1:8000"
npm run dev
```

Open http://localhost:3000. The dashboard refreshes every five seconds. A blank telemetry section means no regional state has yet been persisted to the database configured for the API.

## Engineering conventions

1. Power is MW, stored battery energy is MWh, and time intervals are hours.
2. Region IDs are configurable. Sample IDs: ISB, RWP, LHR, KHI.
3. Offers must respect provider reserves and available power.
4. Allocation must not exceed the requested power.
5. Negotiation with participant confirmations is not a formal consensus protocol such as Raft or Paxos.
6. Electrical validation occurs before transaction commitment. The coordination service requires a validation callback and does not provide a substitute power-flow solver.
7. Use asyncio for I/O and multiprocessing for CPU-intensive work.
8. Parallel execution is not necessarily faster. Measure it with repeated runs and report the observed result.
9. A heartbeat timeout indicates suspected peer unavailability, not proof that a remote process crashed.
10. Equal-version conflicting transaction snapshots are surfaced as conflicts rather than silently overwritten.
11. Never commit secrets, virtual environments, node_modules, Next.js build output or local database files.

## Current module boundaries

- Coordination: request and offer allocation, transaction lifecycle, confirmations and validation gate.
- Parallel processing: sequential and process-pool sensitivity evaluation with reproducible result comparison.
- Storage: one SQLite database per node, with version-aware transaction writes.
- Fault tolerance: peer heartbeat observation, timeout suspicion and conservative transaction snapshot reconciliation.
- Monitoring: read-only FastAPI endpoints.
- Dashboard: Next.js monitoring client. It is not a coordinator.

Networking and electrical model integration remain separate interfaces for the networking and electrical workstreams. See docs/INTERFACES.md and docs/INTEGRATION.md.

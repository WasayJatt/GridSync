# GridSync

A decentralized distributed smart-grid management **simulation** 

> Academic software simulation only. It does not control physical electricity infrastructure or represent actual electricity transfers between Pakistani cities.


## Architecture

- Four configurable independent regional node processes.
- Peer-to-peer gRPC communication using Protocol Buffers.
- Static peer configuration initially.
- Decentralized request, offer, proposal, confirmation and validation workflow.
- One shared logical electrical network model for validating proposed operating plans.
- Multiprocessing for independent CPU-intensive scenario evaluation.
- SQLite local persistence per node.
- FastAPI monitoring API and Next.js dashboard.
- Direct process execution first, Docker after integration.

## Structure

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
├── pyproject.toml
└── README.md
```

## Setup (Windows PowerShell)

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

## Run starter demos

```powershell
python scripts/run_coordination_demo.py
python scripts/run_parallel_benchmark.py
pytest
```

## Engineering conventions

1. Power is MW, stored battery energy is MWh, and time intervals are hours.
2. Region IDs are configurable. Sample IDs: `ISB`, `RWP`, `LHR`, `KHI`.
3. Offers must respect provider reserves and available power.
4. Allocation must not exceed the requested power.
5. Negotiation with participant confirmations is not a formal consensus protocol such as Raft or Paxos.
6. Electrical validation occurs before transaction commitment.
7. Use `asyncio` for I/O and multiprocessing for CPU-intensive work.
8. Parallel execution is not necessarily faster. Measure it.
9. Never commit secrets, `.venv`, `node_modules`, or local database files.

## Git workflow

Create a feature branch, commit focused changes and open a pull request into `main`. Keep `main` runnable. Coordinate interface changes with affected teammates.

## Integration milestones

1. Agree on shared message schemas in `docs/INTERFACES.md`.
2. Implement and test modules independently.
3. Generate gRPC Python code from `proto/gridsync.proto`.
4. Connect regional node processes.
5. Integrate electrical validation, persistence and fault recovery.
6. Connect monitoring API and dashboard.
7. Run repeatable performance and fault-injection experiments.

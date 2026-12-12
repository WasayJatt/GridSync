# Implementation and integration guide

## Implemented in this branch

- Deterministic offer allocation with reserve protection and a strict request ceiling.
- Transaction confirmation tracking, duplicate confirmation handling, rejection, deadline expiry, version tracking and abort.
- A coordination service that gates commitment on full provider confirmation and a required electrical validation callback.
- Process-pool scenario evaluation and sequential comparison using the same deterministic sensitivity sweep.
- Repeated benchmark measurements with median and standard deviation.
- SQLite storage for per-node state, versioned transactions, peer observations and event history.
- Heartbeat tracking with HEALTHY, UNKNOWN and SUSPECTED_UNAVAILABLE states.
- Conservative snapshot reconciliation that does not silently resolve equal-version conflicts.
- FastAPI read-only monitoring endpoints and a responsive Next.js dashboard.
- Tests for coordination state transitions, storage, peer timeouts, reconciliation, API responses and parallel result equivalence.

## Integrating networking

The gRPC service should convert Protocol Buffer messages into EnergyRequest and EnergyOffer objects, then invoke CoordinationService. It should route confirmations to the transaction identified by transaction_id. The transport layer must handle RPC deadlines and duplicate message delivery. It should not commit transactions directly.

## Integrating the electrical model

Atif's electrical module should expose a validation function compatible with a callable that accepts AllocationProposal and returns true only when the proposed operating plan passes the agreed electrical constraints. Return false for a failed or non-convergent power-flow validation. The coordination core deliberately does not treat a basic regional power-balance check as a substitute for the shared network model.

## Integrating storage and fault tolerance

Instantiate SQLiteStore with a database path owned by the local node. Pass it to CoordinationService to persist transaction versions and lifecycle events. Pass it to PeerMonitor to persist peer heartbeat observations. Persist RegionalState snapshots through RegionalState.persist(store).

Do not share one SQLite database file between regional nodes on different machines. Transfer reconciliation snapshots through the networking layer and call reconcile_transaction_records before applying a recovered copy. Equal-version differences require explicit conflict handling.

## Monitoring API and dashboard

Run the FastAPI app with GRIDSYNC_DB_PATH pointing to the local node's database. Run the Next.js dashboard with NEXT_PUBLIC_GRID_API_URL pointing to the API. Configure GRIDSYNC_CORS_ORIGINS for the dashboard origin when the ports or hosts differ.

The dashboard displays data persisted by node processes. It does not fabricate regional telemetry and may remain empty until nodes publish state.

## Verification

Run:

```bash
pip install -e ".[dev]"
pytest -q
python scripts/run_coordination_demo.py
python scripts/run_parallel_benchmark.py
```

For the dashboard:

```bash
cd dashboard
npm install
npm run typecheck
npm run build
```

The benchmark must be run on the target hardware. Record actual median times, process count, scenario count, samples per scenario and hardware details in the final report. Do not present expected speedup as a measured result.

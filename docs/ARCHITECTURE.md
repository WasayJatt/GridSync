# Architecture

GridSync runs four independently managed regional node processes connected through peer-to-peer gRPC with static peer configuration. No component is a central decision-maker: each node decides for its own region, and the dashboard only observes.

```mermaid
flowchart TB
  subgraph Dashboard["Next.js dashboard (read-only)"]
    UI[React Flow topology · Plotly charts · tables]
  end
  subgraph ISB["Node ISB (one OS process)"]
    direction TB
    API1[FastAPI monitoring API] --- DB1[(SQLite ISB)]
    RT1[RegionalNode runtime<br/>asyncio event loop] --- DB1
    RT1 --- GRPC1[grpc.aio server + client pool]
    RT1 --- POOL1[[ProcessPool: pandapower validation,<br/>scenario planning]]
  end
  RWP[Node RWP] & LHR[Node LHR] & KHI[Node KHI]
  UI -->|HTTP GET / SSE| API1
  UI --> RWP & LHR & KHI
  GRPC1 <-->|gRPC: requests, offers, proposals,<br/>outcomes, heartbeats, snapshots| RWP & LHR & KHI
  RWP <--> LHR <--> KHI
```

## Inside a node

| Component | Module | Responsibility |
|---|---|---|
| Config | `nodes/config.py` | Typed loader; env overrides for hosts, tick and epoch |
| Regional model | `nodes/grid.py`, `nodes/battery.py`, `nodes/profiles.py` | Generation, renewables, demand, battery dispatch (§6.1, §6.2), contracts, capacity holds |
| Runtime | `nodes/runtime.py` | Tick, heartbeat, timeout, metrics and anti-entropy loops; recovery; embedded API |
| Transport | `networking/` | grpc.aio servicer/client, dedup cache, Lamport clock, metrics interceptor, fault injector |
| Requester role | `coordination/orchestrator.py` | Steps 1–9 of §6.3 and the adjustment round |
| Provider role | `coordination/provider.py` | Offers, holds, confirmation, outcome application |
| Commit gate | `coordination/engine.py`, `transactions.py` | Versioned lifecycle; commits only after confirmations and validation |
| Electrical | `electrical/` | Shared pandapower model; convergence, voltage, loading and islanding checks; N-1 |
| Parallel | `parallel/` | Scenario sweep, support planner, contingency workload, benchmarks |
| Fault tolerance | `fault_tolerance/monitor.py` | Heartbeat suspicion; snapshot reconciliation |
| Storage | `storage/sqlite_store.py` | Per-node SQLite (WAL): state, history, transactions, peers, events, validations, metrics |

### Concurrency model

- **asyncio + grpc.aio** handles every network operation on one event loop per node (§4.3). Peer calls fan out concurrently with `asyncio.gather`.
- **ProcessPoolExecutor** (started with `spawn`) runs CPU-bound work: power-flow validation, candidate-plan validation and scenario evaluation (§4.4, §6.5). The loop awaits it through `run_in_executor`, so heartbeats keep flowing during long computations.
- Only one negotiation per node runs at a time (`asyncio.Lock`); incoming requests from peers are served concurrently.

## Negotiation sequence

```mermaid
sequenceDiagram
  participant R as Requester (ISB)
  participant P1 as Provider (RWP)
  participant P2 as Provider (LHR)
  participant V as Process pool (pandapower)
  R->>R: shortage detected for interval t+1, parallel support planning
  par
    R->>P1: RequestEnergy(tx, MW, deadline)
    R->>P2: RequestEnergy
  end
  P1-->>R: EnergyResponse(offer, reserve)
  P2-->>R: EnergyResponse(offer, reserve)
  R->>R: allocate (reserve-aware, ≤ request), PROPOSED v1
  par
    R->>P1: SubmitProposal
    R->>P2: SubmitProposal
  end
  P1-->>R: ack accepted (capacity held)
  P2-->>R: ack accepted (capacity held)
  R->>V: validate plan (convergence, voltage, line loading, islanding)
  V-->>R: ValidationResult
  R->>R: COMMITTED or VALIDATION_FAILED (versioned, persisted)
  par
    R->>P1: NotifyOutcome(state, version, payload)
    R->>P2: NotifyOutcome
  end
  P1->>P1: hold → export contract (or release)
```

Failure handling:
- An unreachable participant aborts the transaction.
- A rejection or an expired deadline is terminal.
- A validator crash counts as a failed validation, never a commit.
- Providers' holds expire by TTL if the requester disappears.
- A lost `NotifyOutcome` is repaired by reconciliation.

## Transaction safety

A transaction commits only if the allocation fully covers the (possibly reduced) request, every selected provider confirmed, and the electrical validator returned success.

Every lifecycle change increments the version, and SQLite rejects lower versions. The requester's persisted record is exactly what it sends in `NotifyOutcome`, so replicas compare **IDENTICAL** at equal versions. Equal-version differences are reported as **CONFLICT** and never overwritten.

This is a reconciliation aid, not a consensus protocol.

## Fault monitoring and recovery

| Mechanism | Behaviour |
|---|---|
| Heartbeats | Every 1 s, carrying `NodeStatus` and a Lamport timestamp |
| Suspicion | No heartbeat for 4 s → `SUSPECTED_UNAVAILABLE`; excluded from new transactions |
| Recovery | A later heartbeat → `HEALTHY` → pull `ListTransactions(involving=me)` and reconcile |
| Anti-entropy | Every 10 s with every healthy peer; repairs outcomes lost to message drops |
| Restart | Restores battery state, aborts own in-flight transactions (version + 1), rejoins on the shared clock |
| Duplicates | Server-side idempotency cache returns the original response |
| Retries | Exponential backoff with jitter, only for deduplicated RPCs |

## Monitoring boundary

Each node embeds a read-only FastAPI app over its own database. The dashboard combines all node APIs: it merges transaction copies by highest version and shows topology, power profiles, state of charge, latency, validations, peer matrix, speedup and events. It never issues allocation decisions.

# Shared interfaces and integration contract

The authoritative contract is [proto/gridsync.proto](../proto/gridsync.proto). Changes must be additive: never renumber or reuse a field. After editing, run `python scripts/gen_proto.py`; CI fails if the committed stubs are stale.

## Conventions

- `node_id`: a stable string such as `ISB`.
- Power is in MW, stored energy in MWh, and intervals in hours.
- Every transaction message carries a unique `transaction_id` and a Lamport timestamp `lamport`.
- `sim_interval` identifies the simulated hour a plan applies to; nodes negotiate for the *next* interval.
- Each node owns its local SQLite database.

## RPCs

| RPC | Direction | Purpose | Idempotency key |
|---|---|---|---|
| `GetStatus` | any → node | Current `NodeStatus` | — |
| `RequestEnergy` | requester → peers | Ask for support; response carries the offer | (tx, requester) |
| `SubmitOffer` | provider → requester | Asynchronous offer (compatibility path) | (tx, provider) |
| `SubmitProposal` | requester → providers | Allocation; the ack's `accepted` is the confirmation | (tx, requester, version) |
| `ConfirmProposal` | provider → requester | Late or asynchronous confirmation | (tx, participant, version) |
| `NotifyOutcome` | requester → providers | Terminal state plus the requester's record | (tx, version) |
| `Heartbeat` | node ↔ node | Liveness plus `NodeStatus` in both directions | — |
| `GetTransaction` | any → node | One versioned snapshot | — |
| `ListTransactions` | any → node | Snapshots involving a node (reconciliation) | — |

Each sender adds an `x-gridsync-node` metadata header with its own node id. The server uses it for partition simulation.

## Domain mapping

| Proto | Domain (`gridsync.coordination`) |
|---|---|
| `EnergyRequest` | `EnergyRequest(transaction_id, requesting_node, requested_power_mw, deadline_seconds)` |
| `EnergyResponse` | `EnergyOffer(transaction_id, offering_node, available_power_mw, reserve_power_mw)` |
| `AllocationProposal` | `AllocationProposal(..., requested_power_mw, allocations, proposal_version)` |
| `TransactionSnapshot.payload_json` | `Transaction.to_record()` (includes `metadata.sim_interval`) |

## Transaction lifecycle

```
PROPOSED → AWAITING_CONFIRMATIONS → VALIDATING → COMMITTED
```

Terminal failure states: `REJECTED`, `EXPIRED`, `VALIDATION_FAILED`, `ABORTED`. The orchestrator also reports `NO_OFFERS` when no peer can help; in that case no transaction is created.

## Electrical validator

```python
validate_plan(spec: NetworkSpec, plan: PlanInput, excluded_lines=frozenset()) -> ValidationResult
# ValidationResult: valid, converged, reasons[], bus_vm_pu{}, line_loading_percent{},
#                   line_flow_mw{}, max_line_loading_percent, losses_mw, contingency
```

The function is pure and picklable, and it never raises for an infeasible plan.

## Module boundaries

- **Networking** transports messages and never decides allocations or commits.
- **Coordination** has no gRPC or pandapower dependency in its core (`engine.py`, `transactions.py`, `allocator.py`, `models.py`).
- **Electrical** validates plans; it is not the decision-maker.
- **Monitoring and dashboard** are read-only.

# Shared interfaces and integration contract

Use these contracts when integrating the regional node processes. Keep changes backward-compatible where possible and coordinate schema changes through review.

## Conventions

- node_id: stable string such as ISB.
- Power: MW.
- Stored battery energy: MWh.
- Time interval: hours.
- Every transaction message carries a unique transaction_id.
- Each node owns its local SQLite database.

## Message concepts

**Energy request:** transaction_id, requesting_node, requested_power_mw, created_at, deadline_seconds.

**Energy offer:** transaction_id, offering_node, available_power_mw, reserve_power_mw, acceptance status.

**Allocation proposal:** transaction_id, requesting_node, provider-to-MW allocations, proposal version, confirmations and electrical validation status.

## Module boundaries

- **Coordination:** pure-Python request/offer allocation, proposal creation, confirmation tracking and transaction lifecycle. No gRPC or pandapower dependency in the core algorithm.
- **Parallel processing:** sequential and process-pool sensitivity analysis over independent operating scenarios. The two modes must return equivalent ordered results.
- **Networking:** gRPC server/client wrappers, asynchronous peer requests, offers, proposals, confirmations and heartbeats. Networking transports messages; it does not decide allocations.
- **Electrical:** validate an operating plan and return validity, reasons, convergence and relevant power-flow metrics.
- **Storage:** local per-node persistence for node state, transactions, peer observations and event history.
- **Fault tolerance:** heartbeat timeout status and transaction snapshot reconciliation. Timeout is suspected unavailability, not proof of process failure.
- **Monitoring and dashboard:** read-only observability. Neither component becomes the central decision-making authority.

## Transaction lifecycle

CREATED -> REQUESTING_OFFERS -> PROPOSED -> AWAITING_CONFIRMATIONS -> VALIDATING -> COMMITTED

Failure states include REJECTED, EXPIRED, VALIDATION_FAILED and ABORTED.

The current CoordinationService operates after offers have been collected. It tracks provider confirmations and requires an injected electrical validation callback before commitment. Ali's networking layer must call this service with received offers and participant confirmations. Atif's electrical adapter must supply the callback. No transaction may be marked COMMITTED before both conditions succeed.

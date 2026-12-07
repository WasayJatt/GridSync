# Shared interfaces and integration contract

Agree on these contracts before integrating modules. Update this document through pull requests.

## Conventions

- `node_id`: stable string such as `ISB`.
- Power: MW.
- Stored energy: MWh.
- Time interval: hours.
- Every transaction message carries a unique `transaction_id`.

## Message concepts

**Energy request:** `transaction_id`, `requesting_node`, `requested_power_mw`, `created_at`, `deadline_seconds`.

**Energy offer:** `transaction_id`, `offering_node`, `available_power_mw`, `reserve_power_mw`, acceptance status.

**Allocation proposal:** `transaction_id`, `requesting_node`, provider-to-MW allocations, proposal version, confirmations and electrical validation status.

## Module boundaries

- **Wasay, coordination:** pure-Python request/offer allocation, proposal creation and transaction lifecycle. No gRPC or pandapower dependency in the initial algorithm.
- **Wasay, parallel:** sequential and parallel scenario evaluation with comparable results.
- **Ali Shoaib, networking:** async peer requests, offers, proposals, confirmations and heartbeats. Networking transports messages; it does not decide allocations.
- **Atif, electrical:** validate an operating plan and return `valid`, reasons, convergence and relevant power-flow metrics.
- **Hamna, storage/fault tolerance:** local transaction and node-state persistence, heartbeat status, recovery and reconciliation.

## Suggested transaction lifecycle

`CREATED -> REQUESTING_OFFERS -> PROPOSED -> AWAITING_CONFIRMATIONS -> VALIDATING -> COMMITTED`

Failure states may include `REJECTED`, `EXPIRED`, `VALIDATION_FAILED` and `ABORTED`.

Never mark a transaction `COMMITTED` before required confirmations and successful electrical validation.

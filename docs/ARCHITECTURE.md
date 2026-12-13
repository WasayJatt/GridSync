# Architecture notes

GridSync runs four independently managed regional node processes connected through peer-to-peer gRPC. Peer discovery is static in the initial implementation. The dashboard monitors the system and is not its decision-making authority.

One shared logical interconnected electrical network model validates proposed operating plans. It is not a distributed power-flow solver. The coordination package accepts an electrical validation callback so the electrical module can be integrated without adding a pandapower dependency to the negotiation algorithm.

Use asyncio and grpc.aio for network I/O. Use multiprocessing for CPU-intensive scenario work. Do not run blocking pandapower calculations directly on an async event loop.

## Transaction safety

A transaction moves through offer collection, proposal, provider confirmations, electrical validation and commitment. It must not commit unless the requested allocation is fully covered, all selected providers confirm, and the electrical validator returns success. A rejection, expiry, failed validation or abort is terminal.

Transaction versions increase when the lifecycle changes. SQLite writes reject lower versions. During peer recovery, a higher-version snapshot may be selected; equal-version conflicting snapshots are surfaced for application-level resolution. This is a reconciliation aid, not a consensus protocol or a guarantee of agreement under arbitrary partitions.

## Fault monitoring

The heartbeat monitor reports a peer as SUSPECTED_UNAVAILABLE when no heartbeat is observed within the configured timeout. It does not claim to know whether the peer process crashed or the network path failed. A later heartbeat marks the peer healthy again.

## Monitoring boundary

FastAPI exposes read-only regional state, peer state, transaction records, summary metrics and audit events. The Next.js dashboard consumes those endpoints and does not issue allocation decisions or transaction commits.

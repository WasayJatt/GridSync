# Architecture notes

The initial design has four independent regional node processes connected through peer-to-peer gRPC. Peer discovery is static. The dashboard monitors the system and is not its decision-making authority.

One shared logical interconnected electrical network model validates proposed operating plans. It is not a distributed power-flow solver.

Use `asyncio` / `grpc.aio` for network I/O. Use multiprocessing for CPU-intensive scenario work. Do not run blocking pandapower calculations directly on an async event loop.

A timeout indicates suspected peer unavailability from the observer's perspective. It does not prove that the remote process crashed; a network partition can look similar.

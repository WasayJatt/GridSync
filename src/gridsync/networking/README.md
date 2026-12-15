# Networking module

Owner: Ali Shoaib.

grpc.aio transport between regional nodes. It transports messages and never decides allocations or commits.

| File | Purpose |
|---|---|
| `generated/` | Stubs from `proto/gridsync.proto`. Regenerate with `python scripts/gen_proto.py`; CI runs `--check`. |
| `server.py` | `RegionalNodeServicer`: validates and converts messages, deduplicates, updates the Lamport clock, delegates to the node (`NodeHandlers`) |
| `client.py` | `PeerClientPool`: one channel per peer, per-call deadlines, concurrent `broadcast`, backoff and jitter retries for deduplicated RPCs only |
| `convert.py` | Proto ⇄ domain conversions |
| `dedup.py` | Bounded idempotency cache; duplicates return the original response |
| `clock.py` | Lamport logical clock |
| `metrics.py` | Counters, latency percentiles, and a client interceptor that also tags the sender id |
| `faults.py` | Server interceptor for experiments: drop rate, delay, blocked peers (partition), hot-reloaded from `data/faults/<ID>.json` |

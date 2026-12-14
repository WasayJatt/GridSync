"""Communication metrics (proposal section 8.3) and gRPC client interceptor."""

import time
from collections import defaultdict, deque
from statistics import mean
from threading import Lock

import grpc

SENDER_METADATA_KEY = "x-gridsync-node"


def _percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))
    return ordered[index]


class MetricsRegistry:
    """Thread-safe counters and bounded latency samples per RPC method."""

    def __init__(self, sample_size: int = 2000) -> None:
        self._lock = Lock()
        self._counters: dict[str, float] = defaultdict(float)
        self._latency: dict[str, deque] = defaultdict(lambda: deque(maxlen=sample_size))

    def inc(self, name: str, amount: float = 1.0) -> None:
        with self._lock:
            self._counters[name] += amount

    def observe_latency(self, method: str, seconds: float) -> None:
        with self._lock:
            self._latency[method].append(seconds * 1000.0)

    def counter(self, name: str) -> float:
        with self._lock:
            return self._counters.get(name, 0.0)

    def snapshot(self) -> dict:
        with self._lock:
            counters = dict(self._counters)
            latency = {k: list(v) for k, v in self._latency.items()}
        return {
            "counters": dict(sorted(counters.items())),
            "latency_ms": {
                method: {
                    "count": len(samples),
                    "mean": mean(samples) if samples else 0.0,
                    "p50": _percentile(samples, 0.50),
                    "p95": _percentile(samples, 0.95),
                    "max": max(samples) if samples else 0.0,
                }
                for method, samples in sorted(latency.items())
            },
        }


def _short(method: str) -> str:
    return method.rsplit("/", 1)[-1]


class MetricsClientInterceptor(grpc.aio.UnaryUnaryClientInterceptor):
    """Counts sent messages, latency, failures and timeouts; tags calls with the sender id."""

    def __init__(self, metrics: MetricsRegistry, node_id: str) -> None:
        self._metrics = metrics
        self._node_id = node_id

    async def intercept_unary_unary(self, continuation, client_call_details, request):
        method = _short(client_call_details.method.decode() if isinstance(
            client_call_details.method, bytes) else client_call_details.method)
        metadata = list(client_call_details.metadata or [])
        metadata.append((SENDER_METADATA_KEY, self._node_id))
        details = grpc.aio.ClientCallDetails(
            client_call_details.method,
            client_call_details.timeout,
            metadata,
            client_call_details.credentials,
            client_call_details.wait_for_ready,
        )
        self._metrics.inc("messages_sent_total")
        self._metrics.inc(f"sent.{method}")
        self._metrics.inc("bytes_sent_total", request.ByteSize())
        started = time.perf_counter()
        try:
            call = await continuation(details, request)
            response = await call
        except grpc.aio.AioRpcError as exc:
            self._metrics.inc("rpc_failures_total")
            self._metrics.inc(f"failed.{method}")
            if exc.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
                self._metrics.inc("rpc_timeouts_total")
            raise
        self._metrics.observe_latency(method, time.perf_counter() - started)
        self._metrics.inc("bytes_received_total", response.ByteSize())
        return response

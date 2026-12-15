"""Asynchronous gRPC client pool for static peers."""

import asyncio
import logging
import random

import grpc

from .generated import gridsync_pb2_grpc as pb_grpc
from .metrics import MetricsClientInterceptor, MetricsRegistry

log = logging.getLogger(__name__)

_RETRYABLE = {grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED}


class PeerCallError(RuntimeError):
    def __init__(self, peer_id: str, method: str, code: grpc.StatusCode | None, detail: str) -> None:
        super().__init__(f"{method} to {peer_id} failed: {code.name if code else 'ERROR'} {detail}")
        self.peer_id = peer_id
        self.method = method
        self.code = code


class PeerClientPool:
    """One channel and stub per peer; per-call deadlines; bounded retries with jitter.

    Retries are used only for calls that the receiver deduplicates, so a retried
    request cannot be applied twice.
    """

    def __init__(
        self,
        node_id: str,
        peers: dict[str, str],
        metrics: MetricsRegistry,
        default_timeout: float = 2.0,
        max_retries: int = 2,
        base_backoff: float = 0.1,
    ) -> None:
        self.node_id = node_id
        self._addresses = dict(peers)
        self._metrics = metrics
        self._timeout = default_timeout
        self._max_retries = max_retries
        self._base_backoff = base_backoff
        self._channels: dict[str, grpc.aio.Channel] = {}
        self._stubs: dict[str, pb_grpc.RegionalNodeStub] = {}

    @property
    def peer_ids(self) -> list[str]:
        return sorted(self._addresses)

    def _stub(self, peer_id: str) -> pb_grpc.RegionalNodeStub:
        stub = self._stubs.get(peer_id)
        if stub is None:
            address = self._addresses[peer_id]
            channel = grpc.aio.insecure_channel(
                address,
                interceptors=[MetricsClientInterceptor(self._metrics, self.node_id)],
                options=[
                    ("grpc.keepalive_time_ms", 10_000),
                    ("grpc.initial_reconnect_backoff_ms", 200),
                    ("grpc.max_reconnect_backoff_ms", 2_000),
                ],
            )
            self._channels[peer_id] = channel
            stub = self._stubs[peer_id] = pb_grpc.RegionalNodeStub(channel)
        return stub

    async def call(self, peer_id: str, method: str, request, *, timeout: float | None = None,
                   retry: bool = False):
        if peer_id not in self._addresses:
            raise KeyError(f"Unknown peer {peer_id}")
        attempts = 1 + (self._max_retries if retry else 0)
        deadline = timeout or self._timeout
        last_error: grpc.aio.AioRpcError | None = None
        for attempt in range(attempts):
            try:
                return await getattr(self._stub(peer_id), method)(request, timeout=deadline)
            except grpc.aio.AioRpcError as exc:
                last_error = exc
                if exc.code() not in _RETRYABLE or attempt == attempts - 1:
                    break
                self._metrics.inc("rpc_retries_total")
                backoff = self._base_backoff * (2 ** attempt)
                await asyncio.sleep(backoff + random.uniform(0, backoff))
        code = last_error.code() if last_error else None
        detail = last_error.details() if last_error else ""
        raise PeerCallError(peer_id, method, code, detail or "")

    async def broadcast(self, peer_ids, method: str, build_request, *, timeout: float | None = None,
                        retry: bool = False) -> dict:
        """Call many peers concurrently; returns peer_id -> response or PeerCallError."""
        peer_ids = list(peer_ids)

        async def one(peer_id):
            try:
                return await self.call(peer_id, method, build_request(peer_id), timeout=timeout, retry=retry)
            except PeerCallError as exc:
                return exc

        results = await asyncio.gather(*(one(p) for p in peer_ids))
        return dict(zip(peer_ids, results, strict=False))

    async def close(self) -> None:
        channels = list(self._channels.values())
        self._channels.clear()
        self._stubs.clear()
        await asyncio.gather(*(c.close() for c in channels), return_exceptions=True)

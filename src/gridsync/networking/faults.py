"""Controlled fault injection for fault-tolerance experiments (proposal section 8.5).

Settings come from GRIDSYNC_FAULTS (JSON) at startup and can be changed while the
node runs by writing a JSON file that the node polls, e.g. data/faults/ISB.json:

    {"drop_rate": 0.2, "delay_ms": 300, "blocked_peers": ["RWP"]}

blocked_peers simulates a network partition: requests from those peers fail with
UNAVAILABLE. This is for experiments only and is disabled by default.
"""

import asyncio
import json
import os
import random
from dataclasses import dataclass, field
from pathlib import Path

import grpc

from .metrics import SENDER_METADATA_KEY


@dataclass(slots=True)
class FaultSettings:
    drop_rate: float = 0.0
    delay_ms: float = 0.0
    blocked_peers: set[str] = field(default_factory=set)

    @classmethod
    def from_mapping(cls, data: dict) -> "FaultSettings":
        drop = float(data.get("drop_rate", 0.0))
        if not 0.0 <= drop <= 1.0:
            raise ValueError("drop_rate must be within [0, 1]")
        delay = float(data.get("delay_ms", 0.0))
        if delay < 0:
            raise ValueError("delay_ms must be non-negative")
        return cls(drop, delay, set(data.get("blocked_peers", [])))

    @property
    def active(self) -> bool:
        return bool(self.drop_rate or self.delay_ms or self.blocked_peers)


class FaultInjector:
    def __init__(self, settings: FaultSettings | None = None, control_file: Path | None = None,
                 rng: random.Random | None = None) -> None:
        self.settings = settings or FaultSettings()
        self.control_file = control_file
        self._mtime: float | None = None
        self._rng = rng or random.Random()

    @classmethod
    def from_env(cls, node_id: str) -> "FaultInjector":
        raw = os.getenv("GRIDSYNC_FAULTS")
        settings = FaultSettings.from_mapping(json.loads(raw)) if raw else FaultSettings()
        directory = os.getenv("GRIDSYNC_FAULTS_DIR", "data/faults")
        return cls(settings, Path(directory) / f"{node_id}.json")

    def reload(self) -> bool:
        """Apply the control file if it changed; a removed file clears faults."""
        if self.control_file is None:
            return False
        try:
            mtime = self.control_file.stat().st_mtime
        except FileNotFoundError:
            if self._mtime is not None:
                self._mtime = None
                self.settings = FaultSettings()
                return True
            return False
        if mtime == self._mtime:
            return False
        try:
            data = json.loads(self.control_file.read_text(encoding="utf-8") or "{}")
            self.settings = FaultSettings.from_mapping(data)
        except (OSError, ValueError):
            return False
        self._mtime = mtime
        return True

    def should_drop(self, sender: str | None) -> bool:
        s = self.settings
        if sender and sender in s.blocked_peers:
            return True
        return s.drop_rate > 0 and self._rng.random() < s.drop_rate


class FaultInjectionInterceptor(grpc.aio.ServerInterceptor):
    def __init__(self, injector: FaultInjector, metrics=None) -> None:
        self._injector = injector
        self._metrics = metrics

    async def intercept_service(self, continuation, handler_call_details):
        handler = await continuation(handler_call_details)
        if handler is None or handler.unary_unary is None:
            return handler
        metadata = dict(handler_call_details.invocation_metadata or ())
        sender = metadata.get(SENDER_METADATA_KEY)
        injector = self._injector
        metrics = self._metrics
        inner = handler.unary_unary

        async def wrapped(request, context):
            settings = injector.settings
            if settings.delay_ms:
                await asyncio.sleep(settings.delay_ms / 1000.0)
            if injector.should_drop(sender):
                if metrics is not None:
                    metrics.inc("injected_drops_total")
                await context.abort(grpc.StatusCode.UNAVAILABLE, "Injected fault")
            return await inner(request, context)

        return grpc.unary_unary_rpc_method_handler(
            wrapped,
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )

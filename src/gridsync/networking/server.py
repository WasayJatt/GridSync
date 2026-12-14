"""grpc.aio server: converts messages and delegates to the node. It never commits."""

import logging
from typing import Protocol

import grpc

from gridsync.coordination import AllocationProposal
from gridsync.nodes.region import RegionalState

from . import convert
from .clock import LamportClock
from .dedup import DedupCache
from .faults import FaultInjectionInterceptor, FaultInjector
from .generated import gridsync_pb2 as pb
from .generated import gridsync_pb2_grpc as pb_grpc
from .metrics import SENDER_METADATA_KEY, MetricsRegistry

log = logging.getLogger(__name__)


class NodeHandlers(Protocol):
    """Domain-level callbacks implemented by the regional node runtime."""

    node_id: str

    def current_state(self) -> RegionalState: ...
    def health_label(self) -> str: ...
    async def on_energy_request(self, request: convert.IncomingRequest): ...
    async def on_offer(self, offer: pb.EnergyOffer) -> tuple[bool, str]: ...
    async def on_proposal(
        self, proposal: AllocationProposal, deadline_unix_ms: int, sim_interval: int
    ) -> tuple[bool, str]: ...
    async def on_confirmation(
        self, transaction_id: str, participant: str, accepted: bool, version: int
    ) -> tuple[bool, str]: ...
    async def on_outcome(self, notice: convert.OutcomeNotice) -> tuple[bool, str]: ...
    async def on_heartbeat(self, peer_id: str, status: dict | None) -> None: ...
    def get_transaction(self, transaction_id: str) -> dict | None: ...
    def list_transactions_involving(self, node_id: str, limit: int) -> list[dict]: ...


def _sender(context) -> str | None:
    for key, value in context.invocation_metadata() or ():
        if key == SENDER_METADATA_KEY:
            return value
    return None


class RegionalNodeServicer(pb_grpc.RegionalNodeServicer):
    def __init__(self, node: NodeHandlers, clock: LamportClock, metrics: MetricsRegistry,
                 dedup: DedupCache | None = None) -> None:
        self._node = node
        self._clock = clock
        self._metrics = metrics
        self._dedup = dedup or DedupCache()

    def _received(self, method: str, lamport: int = 0) -> None:
        self._metrics.inc("messages_received_total")
        self._metrics.inc(f"received.{method}")
        self._clock.observe(lamport)

    def _ack(self, accepted: bool, message: str) -> pb.OperationAck:
        return pb.OperationAck(
            accepted=accepted, message=message,
            lamport=self._clock.tick(), responder_node_id=self._node.node_id,
        )

    async def _cached(self, key, factory):
        cached = self._dedup.get(key)
        if cached is not None:
            self._metrics.inc("duplicate_messages_total")
            return cached
        response = await factory()
        self._dedup.put(key, response)
        return response

    async def GetStatus(self, request, context):
        self._received("GetStatus")
        return convert.status_to_pb(self._node.current_state(), self._node.health_label())

    async def RequestEnergy(self, request, context):
        self._received("RequestEnergy", request.lamport)
        try:
            incoming = convert.request_from_pb(request)
        except ValueError as exc:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(exc))

        async def respond():
            decision = await self._node.on_energy_request(incoming)
            return pb.EnergyResponse(
                transaction_id=request.transaction_id,
                responding_node_id=self._node.node_id,
                can_support=decision.can_support,
                available_power_mw=decision.available_power_mw,
                reserve_power_mw=decision.reserve_power_mw,
                reason=decision.reason,
                lamport=self._clock.tick(),
            )

        return await self._cached(("RequestEnergy", request.transaction_id, request.requesting_node_id), respond)

    async def SubmitOffer(self, request, context):
        self._received("SubmitOffer", request.lamport)

        async def respond():
            accepted, message = await self._node.on_offer(request)
            return self._ack(accepted, message)

        return await self._cached(("SubmitOffer", request.transaction_id, request.offering_node_id), respond)

    async def SubmitProposal(self, request, context):
        self._received("SubmitProposal", request.lamport)
        try:
            proposal = convert.proposal_from_pb(request)
        except ValueError as exc:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(exc))

        async def respond():
            accepted, message = await self._node.on_proposal(
                proposal, request.deadline_unix_ms, request.sim_interval
            )
            return self._ack(accepted, message)

        key = ("SubmitProposal", request.transaction_id, request.requesting_node_id, request.proposal_version)
        return await self._cached(key, respond)

    async def ConfirmProposal(self, request, context):
        self._received("ConfirmProposal", request.lamport)

        async def respond():
            accepted, message = await self._node.on_confirmation(
                request.transaction_id, request.participant_node_id,
                request.accepted, request.proposal_version,
            )
            return self._ack(accepted, message)

        key = ("ConfirmProposal", request.transaction_id, request.participant_node_id, request.proposal_version)
        return await self._cached(key, respond)

    async def NotifyOutcome(self, request, context):
        self._received("NotifyOutcome", request.lamport)
        try:
            notice = convert.outcome_from_pb(request)
        except ValueError as exc:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(exc))

        async def respond():
            accepted, message = await self._node.on_outcome(notice)
            return self._ack(accepted, message)

        key = ("NotifyOutcome", request.transaction_id, request.version)
        return await self._cached(key, respond)

    async def Heartbeat(self, request, context):
        self._received("Heartbeat", request.lamport)
        status = convert.status_from_pb(request.status) if request.HasField("status") else None
        await self._node.on_heartbeat(request.node_id, status)
        return pb.HeartbeatResponse(
            node_id=self._node.node_id,
            received_at_unix_ms=convert.now_ms(),
            healthy=True,
            lamport=self._clock.tick(),
            status=convert.status_to_pb(self._node.current_state(), self._node.health_label()),
        )

    async def GetTransaction(self, request, context):
        self._received("GetTransaction")
        return convert.snapshot_to_pb(self._node.get_transaction(request.transaction_id))

    async def ListTransactions(self, request, context):
        self._received("ListTransactions")
        involving = request.involving_node_id or request.requester_node_id or _sender(context)
        if not involving:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "involving_node_id is required")
        limit = request.limit if 0 < request.limit <= 1000 else 200
        records = self._node.list_transactions_involving(involving, limit)
        return pb.TransactionSnapshotList(snapshots=[convert.snapshot_to_pb(r) for r in records])


async def start_server(
    node: NodeHandlers,
    bind_address: str,
    clock: LamportClock,
    metrics: MetricsRegistry,
    faults: FaultInjector | None = None,
) -> tuple[grpc.aio.Server, int]:
    interceptors = [FaultInjectionInterceptor(faults, metrics)] if faults is not None else []
    server = grpc.aio.server(interceptors=interceptors)
    pb_grpc.add_RegionalNodeServicer_to_server(RegionalNodeServicer(node, clock, metrics), server)
    port = server.add_insecure_port(bind_address)
    if port == 0:
        raise RuntimeError(f"Could not bind gRPC server to {bind_address}")
    await server.start()
    log.info("gRPC server listening", extra={"bind": bind_address, "port": port})
    return server, port

"""Requester-side asynchronous negotiation (proposal section 6.3).

Steps: shortage -> RequestEnergy to healthy peers -> offers -> allocation proposal
-> SubmitProposal (participant confirmations) -> electrical validation off the
event loop -> commit gate in CoordinationService -> NotifyOutcome to participants
-> apply imports locally. If validation fails, one adjustment round validates
alternative provider sets and retries with the best feasible plan.
"""

import asyncio
import logging
import math
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from itertools import combinations

from gridsync.nodes.grid import Contract, RegionalGrid

from .engine import CoordinationService
from .models import EnergyOffer, EnergyRequest, TransactionState

log = logging.getLogger(__name__)

_TERMINAL = {"COMMITTED", "REJECTED", "EXPIRED", "VALIDATION_FAILED", "ABORTED"}


@dataclass(slots=True)
class NegotiationReport:
    transaction_id: str | None
    state: str
    requested_mw: float
    allocated_mw: float
    unmet_mw: float
    providers: dict[str, float] = field(default_factory=dict)
    offers: int = 0
    peers_contacted: int = 0
    duration_ms: float = 0.0
    validation: dict | None = None
    reason: str = ""
    adjusted: bool = False

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__slots__}


class NegotiationOrchestrator:
    def __init__(
        self,
        node_id: str,
        service: CoordinationService,
        grid: RegionalGrid,
        peers,  # PeerClientPool
        healthy_peers: Callable[[], list[str]],
        validate: Callable[[str, list[tuple[str, str, float]], dict[str, float], int], Awaitable],
        validate_many: Callable[[list[tuple[str, list[tuple[str, str, float]], dict[str, float], int]]], Awaitable] | None = None,
        store=None,
        clock=None,
        metrics=None,
        rpc_timeout: float = 2.0,
        deadline_seconds: float = 8.0,
    ) -> None:
        self.node_id = node_id
        self.service = service
        self.grid = grid
        self.peers = peers
        self.healthy_peers = healthy_peers
        self.validate = validate
        self.validate_many = validate_many
        self.store = store
        self.clock = clock
        self.metrics = metrics
        self.rpc_timeout = rpc_timeout
        self.deadline_seconds = deadline_seconds
        self._gate: dict[str, bool] = {}
        self._lock = asyncio.Lock()

    # Used as CoordinationService's validator: returns the precomputed result.
    def validation_gate(self, proposal) -> bool:
        return self._gate.pop(proposal.transaction_id, False)

    def _lamport(self) -> int:
        return self.clock.tick() if self.clock else 0

    def _event(self, event_type: str, transaction_id: str | None, details: dict) -> None:
        if self.store is not None:
            self.store.append_event(event_type, transaction_id, {"node": self.node_id, **details})

    @property
    def busy(self) -> bool:
        return self._lock.locked()

    async def negotiate(self, needed_mw: float, interval: int) -> NegotiationReport:
        """Run one negotiation; only one runs at a time per node."""
        async with self._lock:
            started = time.perf_counter()
            report = await self._negotiate(needed_mw, interval, exclude=set(), adjust=True)
            report.duration_ms = (time.perf_counter() - started) * 1000.0
            if self.metrics is not None:
                self.metrics.inc("transactions_started_total")
                self.metrics.inc(f"transactions_{report.state.lower()}_total")
                self.metrics.observe_latency("CoordinationTransaction", report.duration_ms / 1000.0)
                self.metrics.inc("energy_allocated_mw_total", report.allocated_mw if report.state == "COMMITTED" else 0.0)
            self._event("negotiation_finished", report.transaction_id, report.to_dict())
            return report

    async def _collect_offers(self, transaction_id: str, needed_mw: float, interval: int,
                              exclude: set[str]) -> tuple[list[EnergyOffer], int]:
        from gridsync.networking.generated import gridsync_pb2 as pb

        candidates = [p for p in self.healthy_peers() if p not in exclude]
        if not candidates:
            return [], 0
        deadline_ms = int((time.time() + self.deadline_seconds) * 1000)

        def build(_peer):
            return pb.EnergyRequest(
                transaction_id=transaction_id, requesting_node_id=self.node_id,
                requested_power_mw=needed_mw, deadline_unix_ms=deadline_ms,
                lamport=self._lamport(), sent_at_unix_ms=int(time.time() * 1000), sim_interval=interval,
            )

        responses = await self.peers.broadcast(candidates, "RequestEnergy", build,
                                               timeout=self.rpc_timeout, retry=True)
        offers = []
        for peer, response in responses.items():
            if isinstance(response, Exception):
                self._event("offer_request_failed", transaction_id, {"peer": peer, "error": str(response)})
                continue
            if self.clock:
                self.clock.observe(response.lamport)
            if not response.can_support:
                continue
            try:
                offers.append(EnergyOffer(
                    transaction_id, peer, response.available_power_mw,
                    min(response.reserve_power_mw, response.available_power_mw),
                ))
            except ValueError as exc:
                self._event("offer_invalid", transaction_id, {"peer": peer, "error": str(exc)})
        return offers, len(candidates)

    async def _negotiate(self, needed_mw: float, interval: int, exclude: set[str],
                         adjust: bool, offers_override: list[EnergyOffer] | None = None,
                         base_id: str | None = None) -> NegotiationReport:
        transaction_id = base_id or f"{self.node_id}-{interval}-{uuid.uuid4().hex[:8]}"
        if offers_override is None:
            offers, contacted = await self._collect_offers(transaction_id, needed_mw, interval, exclude)
        else:
            offers = [EnergyOffer(transaction_id, o.offering_node, o.available_power_mw, o.reserve_power_mw)
                      for o in offers_override]
            contacted = len(offers)
        deliverable = sum(o.deliverable_power_mw for o in offers)
        if deliverable <= 1e-6:
            return NegotiationReport(None, "NO_OFFERS", needed_mw, 0.0, needed_mw, offers=len(offers),
                                     peers_contacted=contacted, reason="No peer offered support")

        # No rounding: the allocator must be able to cover the request exactly.
        amount = min(needed_mw, deliverable)
        request = EnergyRequest(transaction_id, self.node_id, amount,
                                deadline_seconds=max(1, math.ceil(self.deadline_seconds)))
        transaction = self.service.start(request, offers, metadata={"sim_interval": interval})
        proposal = transaction.proposal
        providers = {a.provider_node: a.allocated_power_mw for a in proposal.allocations}
        report = NegotiationReport(transaction_id, transaction.state.value, needed_mw, proposal.total_allocated_mw,
                                   max(0.0, needed_mw - proposal.total_allocated_mw), providers,
                                   offers=len(offers), peers_contacted=contacted)

        await self._collect_confirmations(transaction_id, interval)
        transaction = self.service.get(transaction_id)

        if transaction.state == TransactionState.AWAITING_CONFIRMATIONS and transaction.all_confirmed():
            offered = {o.offering_node: o.deliverable_power_mw for o in offers}
            transfers = [(p, self.node_id, mw) for p, mw in providers.items()]
            try:
                result = await self.validate(transaction_id, transfers, offered, interval)
            except Exception as exc:  # a crashed validator must fail safe, never commit
                from gridsync.electrical import ValidationResult

                result = ValidationResult(transaction_id, False, False,
                                          [f"Validator error: {type(exc).__name__}: {exc}"],
                                          {}, {}, {}, 0.0, 0.0)
            report.validation = result.to_dict()
            if self.store is not None:
                self.store.save_validation_result(transaction_id, result.valid, result.to_dict())
            self._gate[transaction_id] = bool(result.valid)
            try:
                self.service.validate_and_commit(transaction_id)
            except ValueError as exc:  # e.g. expired while validating
                report.reason = str(exc)
            transaction = self.service.get(transaction_id)
            if transaction.state.value not in _TERMINAL:
                self.service.abort(transaction_id, report.reason or "Validation gate not reached")
                transaction = self.service.get(transaction_id)
        elif transaction.state not in {TransactionState.REJECTED, TransactionState.EXPIRED}:
            if transaction.state not in {TransactionState.ABORTED}:
                self.service.abort(transaction_id, "Not all participants confirmed")
            transaction = self.service.get(transaction_id)

        report.state = transaction.state.value
        if transaction.state == TransactionState.COMMITTED:
            for provider, mw in providers.items():
                self.grid.add_contract(Contract(transaction_id, provider, mw, interval, "import"))
        await self._notify_outcome(transaction_id, interval)

        if (
            adjust
            and transaction.state == TransactionState.VALIDATION_FAILED
            and len(offers) > 1
        ):
            adjusted = await self._adjust(needed_mw, interval, offers)
            if adjusted is not None:
                adjusted.adjusted = True
                adjusted.reason = f"Adjusted after {transaction_id} failed validation"
                return adjusted
        if not report.reason and report.validation and not report.validation.get("valid", True):
            report.reason = "; ".join(report.validation.get("reasons", []))
        return report

    async def _collect_confirmations(self, transaction_id: str, interval: int) -> None:
        from gridsync.networking import convert

        transaction = self.service.get(transaction_id)
        participants = sorted(transaction.required_participants)
        deadline_ms = int(transaction.deadline_at.timestamp() * 1000) if transaction.deadline_at else 0
        message = convert.proposal_to_pb(transaction.proposal, deadline_ms, interval, self._lamport())
        responses = await self.peers.broadcast(participants, "SubmitProposal", lambda _p: message,
                                               timeout=self.rpc_timeout, retry=True)
        unreachable = []
        for peer in participants:
            response = responses[peer]
            if isinstance(response, Exception):
                unreachable.append(peer)
                continue
            if self.clock:
                self.clock.observe(response.lamport)
            try:
                self.service.confirm(transaction_id, peer, bool(response.accepted))
            except ValueError as exc:
                self._event("confirmation_error", transaction_id, {"peer": peer, "error": str(exc)})
            if not response.accepted:
                break
        transaction = self.service.get(transaction_id)
        if unreachable and transaction.state in {TransactionState.PROPOSED, TransactionState.AWAITING_CONFIRMATIONS}:
            self.service.abort(transaction_id, f"Participants unreachable: {', '.join(unreachable)}")

    async def _notify_outcome(self, transaction_id: str, interval: int) -> None:
        from gridsync.networking import convert

        transaction = self.service.get(transaction_id)
        notice = convert.OutcomeNotice(
            transaction_id=transaction_id,
            requesting_node=self.node_id,
            state=transaction.state.value,
            version=transaction.version,
            allocations=tuple(transaction.proposal.allocations),
            sim_interval=interval,
            # Exactly the record the requester persisted, so replicas compare IDENTICAL.
            payload=transaction.to_record(),
        )
        participants = sorted(transaction.required_participants)
        if not participants:
            return
        message = convert.outcome_to_pb(notice, self._lamport())
        responses = await self.peers.broadcast(participants, "NotifyOutcome", lambda _p: message,
                                               timeout=self.rpc_timeout, retry=True)
        for peer, response in responses.items():
            if isinstance(response, Exception):
                # The participant's hold expires on its own; reconciliation repairs the record later.
                self._event("outcome_delivery_failed", transaction_id, {"peer": peer, "error": str(response)})

    async def _adjust(self, needed_mw: float, interval: int, offers: list[EnergyOffer]) -> NegotiationReport | None:
        """Section 6.4 'returned for adjustment': validate alternative provider subsets in parallel."""
        candidates = []
        for size in range(len(offers) - 1, 0, -1):
            for subset in combinations(sorted(offers, key=lambda o: o.offering_node), size):
                request = EnergyRequest("ADJ", self.node_id, max(1e-6, min(
                    needed_mw, sum(o.deliverable_power_mw for o in subset))))
                from .engine import build_proposal

                proposal = build_proposal(request, [EnergyOffer("ADJ", o.offering_node, o.available_power_mw,
                                                                o.reserve_power_mw) for o in subset])
                transfers = [(a.provider_node, self.node_id, a.allocated_power_mw) for a in proposal.allocations]
                offered = {o.offering_node: o.deliverable_power_mw for o in subset}
                candidates.append((subset, proposal.total_allocated_mw, transfers, offered))
        if not candidates:
            return None
        if self.validate_many is not None:
            results = await self.validate_many([("ADJ", t, o, interval) for _, _, t, o in candidates])
        else:
            results = [await self.validate("ADJ", t, o, interval) for _, _, t, o in candidates]
        feasible = [(c, r) for c, r in zip(candidates, results, strict=False) if r.valid]
        self._event("adjustment_evaluated", None, {"candidates": len(candidates), "feasible": len(feasible)})
        if not feasible:
            return None
        (subset, _total, _t, _o), _r = max(feasible, key=lambda item: item[0][1])
        return await self._negotiate(needed_mw, interval, exclude=set(), adjust=False,
                                     offers_override=list(subset))

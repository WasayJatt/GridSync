"""Provider-side negotiation policy (proposal section 6.3, steps 3, 4, 6 and 9).

A provider evaluates requests against its own resources, holds capacity when it
accepts a proposal, and applies or releases that capacity when the requester
announces the final outcome. It never commits on behalf of the requester.
"""

import time
from dataclasses import dataclass

from gridsync.nodes.grid import Contract, OfferDecision, RegionalGrid

from .models import AllocationProposal

_TERMINAL = {"COMMITTED", "REJECTED", "EXPIRED", "VALIDATION_FAILED", "ABORTED"}
HOLD_GRACE_SECONDS = 2.0


@dataclass(frozen=True, slots=True)
class ProviderResult:
    accepted: bool
    reason: str


class ProviderPolicy:
    def __init__(self, node_id: str, grid: RegionalGrid, store=None, is_available=None) -> None:
        self.node_id = node_id
        self.grid = grid
        self.store = store
        # Callable returning False when this node should not take part (e.g. draining).
        self._is_available = is_available or (lambda: True)

    def _event(self, event_type: str, transaction_id: str, details: dict) -> None:
        if self.store is not None:
            self.store.append_event(event_type, transaction_id, {"node": self.node_id, **details})

    def evaluate_request(self, transaction_id: str, requesting_node: str, requested_mw: float,
                         sim_interval: int, deadline_unix_ms: int) -> OfferDecision:
        if requesting_node == self.node_id:
            return OfferDecision(False, 0.0, 0.0, "Cannot supply own request")
        if deadline_unix_ms and deadline_unix_ms < time.time() * 1000:
            return OfferDecision(False, 0.0, 0.0, "Request deadline already passed")
        if not self._is_available():
            return OfferDecision(False, 0.0, 0.0, "Node not available for coordination")
        if sim_interval and sim_interval <= self.grid.interval:
            return OfferDecision(False, 0.0, 0.0, "Requested interval is not in the future")
        decision = self.grid.evaluate_offer(sim_interval or self.grid.interval + 1)
        self._event(
            "offer_submitted" if decision.can_support else "offer_declined",
            transaction_id,
            {"requesting_node": requesting_node, "requested_mw": requested_mw,
             "available_mw": decision.available_power_mw, "reserve_mw": decision.reserve_power_mw,
             "reason": decision.reason},
        )
        return decision

    def on_proposal(self, proposal: AllocationProposal, deadline_unix_ms: int, sim_interval: int) -> ProviderResult:
        mine = [a for a in proposal.allocations if a.provider_node == self.node_id]
        if not mine:
            return ProviderResult(False, "This node is not a participant in the proposal")
        remaining_s = (deadline_unix_ms / 1000.0 - time.time()) if deadline_unix_ms else 10.0
        if remaining_s <= 0:
            return ProviderResult(False, "Proposal deadline already passed")
        if sim_interval and sim_interval <= self.grid.interval:
            return ProviderResult(False, "Proposal interval is not in the future")
        interval = sim_interval or self.grid.interval + 1
        ok, reason = self.grid.place_hold(
            proposal.transaction_id, mine[0].allocated_power_mw, interval,
            ttl_seconds=remaining_s + HOLD_GRACE_SECONDS,
        )
        self._event(
            "proposal_confirmed" if ok else "proposal_declined",
            proposal.transaction_id,
            {"requesting_node": proposal.requesting_node, "allocated_mw": mine[0].allocated_power_mw,
             "interval": interval, "reason": reason},
        )
        return ProviderResult(ok, reason)

    def on_outcome(self, transaction_id: str, requesting_node: str, state: str, version: int,
                   allocations, sim_interval: int, payload: dict) -> ProviderResult:
        if state not in _TERMINAL:
            return ProviderResult(False, f"Outcome state {state} is not terminal")
        mine = [a for a in allocations if a.provider_node == self.node_id]
        applied = False
        if state == "COMMITTED" and mine:
            applied = self.grid.add_contract(Contract(
                transaction_id, requesting_node, mine[0].allocated_power_mw, sim_interval, "export",
            ))
        else:
            self.grid.release_hold(transaction_id)
        stored = True
        if self.store is not None and payload:
            stored = self.store.save_transaction(transaction_id, state, payload, version=max(1, version))
        self._event(
            "outcome_applied" if applied else "outcome_recorded",
            transaction_id,
            {"state": state, "version": version, "requesting_node": requesting_node},
        )
        return ProviderResult(True, "Applied" if applied else ("Recorded" if stored else "Already recorded"))

"""Requester orchestration with fake peers: rejection, unreachable peers, adjustment."""

import pytest

from gridsync.coordination import CoordinationService
from gridsync.coordination.orchestrator import NegotiationOrchestrator
from gridsync.electrical import ValidationResult
from gridsync.networking import PeerCallError
from gridsync.networking.generated import gridsync_pb2 as pb
from gridsync.nodes.config import load_cluster_config
from gridsync.nodes.grid import RegionalGrid
from gridsync.storage import SQLiteStore


class FakePeers:
    def __init__(self, offers: dict[str, float], accept: dict[str, bool] | None = None,
                 unreachable: set[str] = frozenset()):
        self.offers = offers
        self.accept = accept or {}
        self.unreachable = unreachable
        self.calls: list[tuple[str, str]] = []

    async def broadcast(self, peer_ids, method, build, **_):
        result = {}
        for peer in peer_ids:
            self.calls.append((method, peer))
            if peer in self.unreachable and method in {"SubmitProposal", "NotifyOutcome"}:
                result[peer] = PeerCallError(peer, method, None, "down")
            elif method == "RequestEnergy":
                mw = self.offers.get(peer, 0.0)
                result[peer] = pb.EnergyResponse(can_support=mw > 0, available_power_mw=mw)
            elif method == "SubmitProposal":
                result[peer] = pb.OperationAck(accepted=self.accept.get(peer, True))
            else:
                result[peer] = pb.OperationAck(accepted=True)
        return result


def _validator_rejecting(provider: str):
    async def validate(transaction_id, transfers, offered, interval):
        bad = any(p == provider for p, _, _ in transfers)
        return ValidationResult(transaction_id, not bad, True, ["line overload"] if bad else [],
                                {}, {}, {}, 0.0, 0.0)
    return validate


def _orchestrator(peers, validate):
    store = SQLiteStore(":memory:")
    region = load_cluster_config("config/regions.json").region("ISB")
    grid = RegionalGrid(region, start_interval=10)
    holder = {}
    service = CoordinationService(validator=lambda p: holder["o"].validation_gate(p), store=store)
    orchestrator = NegotiationOrchestrator(
        "ISB", service, grid, peers, healthy_peers=lambda: sorted(peers.offers),
        validate=validate, store=store,
    )
    holder["o"] = orchestrator
    return orchestrator, grid, store


async def test_commit_applies_import_contracts():
    orch, grid, store = _orchestrator(FakePeers({"RWP": 10, "LHR": 25}), _validator_rejecting("none"))
    report = await orch.negotiate(30, 11)
    assert report.state == "COMMITTED"
    assert report.providers == {"LHR": 25, "RWP": 5}
    assert grid.contracted_mw(11, "import") == pytest.approx(30)
    assert store.get_transaction(report.transaction_id)["state"] == "COMMITTED"


async def test_partial_offers_request_only_what_is_deliverable():
    orch, _grid, _ = _orchestrator(FakePeers({"RWP": 8}), _validator_rejecting("none"))
    report = await orch.negotiate(30, 11)
    assert report.state == "COMMITTED"
    assert report.allocated_mw == pytest.approx(8)
    assert report.unmet_mw == pytest.approx(22)


async def test_participant_rejection_never_commits():
    peers = FakePeers({"RWP": 10, "LHR": 25}, accept={"LHR": False})
    orch, grid, _ = _orchestrator(peers, _validator_rejecting("none"))
    report = await orch.negotiate(30, 11)
    assert report.state == "REJECTED"
    assert grid.contracted_mw(11, "import") == 0
    assert ("NotifyOutcome", "LHR") in peers.calls


async def test_participant_unreachable_after_offering_aborts():
    # RWP offers, then becomes unreachable before confirming the proposal.
    peers = FakePeers({"RWP": 10, "LHR": 25}, unreachable={"RWP"})
    orch, grid, store = _orchestrator(peers, _validator_rejecting("none"))
    report = await orch.negotiate(30, 11)
    assert report.state == "ABORTED"
    assert grid.contracted_mw(11, "import") == 0
    assert any(e["event_type"] == "outcome_delivery_failed" for e in store.list_events())


async def test_failed_validation_triggers_adjustment_round():
    peers = FakePeers({"KHI": 40, "LHR": 15})
    orch, grid, store = _orchestrator(peers, _validator_rejecting("KHI"))
    report = await orch.negotiate(30, 11)
    assert report.adjusted
    assert report.state == "COMMITTED"
    assert report.providers == {"LHR": 15}
    states = {t["state"] for t in store.list_transactions()}
    assert {"VALIDATION_FAILED", "COMMITTED"} <= states
    assert grid.contracted_mw(11, "import") == pytest.approx(15)


async def test_fractional_shortfall_still_reaches_terminal_state():
    # Regression: rounding the request up made it exceed the allocation by 1e-7 MW and
    # left the transaction stuck in AWAITING_CONFIRMATIONS.
    peers = FakePeers({"RWP": 14.597549045923770, "LHR": 21.639267316332790, "KHI": 6.363692216979643})
    orch, _grid, store = _orchestrator(peers, _validator_rejecting("none"))
    report = await orch.negotiate(45.66625383672786, 11)
    assert report.state == "COMMITTED"
    assert all(t["state"] in {"COMMITTED"} for t in store.list_transactions())


async def test_validator_crash_fails_safe():
    async def crashing(*_args):
        raise RuntimeError("worker died")

    orch, grid, store = _orchestrator(FakePeers({"RWP": 10}), crashing)
    report = await orch.negotiate(5, 11)
    assert report.state == "VALIDATION_FAILED"
    assert "Validator error" in report.reason
    assert grid.contracted_mw(11, "import") == 0


async def test_no_offers_reports_without_transaction():
    orch, _grid, store = _orchestrator(FakePeers({"RWP": 0}), _validator_rejecting("none"))
    report = await orch.negotiate(30, 11)
    assert report.state == "NO_OFFERS" and report.transaction_id is None
    assert store.list_transactions() == []

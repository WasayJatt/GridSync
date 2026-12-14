import json
import random

import pytest

from gridsync.coordination import Allocation, AllocationProposal
from gridsync.networking import convert
from gridsync.networking.clock import LamportClock
from gridsync.networking.dedup import DedupCache
from gridsync.networking.faults import FaultInjector, FaultSettings
from gridsync.networking.metrics import MetricsRegistry


def test_lamport_clock_send_and_receive_rules():
    clock = LamportClock()
    assert clock.tick() == 1
    assert clock.observe(10) == 11
    assert clock.observe(3) == 12


def test_dedup_cache_returns_cached_response_and_evicts():
    cache = DedupCache(max_entries=2)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.get("a") == 1
    cache.put("c", 3)
    assert cache.get("b") is None
    assert cache.duplicates == 1


def test_metrics_snapshot_percentiles():
    metrics = MetricsRegistry()
    for ms in range(1, 101):
        metrics.observe_latency("RequestEnergy", ms / 1000)
    metrics.inc("messages_sent_total", 3)
    snap = metrics.snapshot()
    assert snap["counters"]["messages_sent_total"] == 3
    assert snap["latency_ms"]["RequestEnergy"]["p50"] == pytest.approx(50, abs=1)
    assert snap["latency_ms"]["RequestEnergy"]["p95"] == pytest.approx(95, abs=1)


def test_fault_injector_partition_and_control_file(tmp_path):
    control = tmp_path / "ISB.json"
    injector = FaultInjector(FaultSettings(), control, rng=random.Random(1))
    assert not injector.should_drop("RWP")
    control.write_text(json.dumps({"blocked_peers": ["RWP"]}))
    assert injector.reload()
    assert injector.should_drop("RWP") and not injector.should_drop("LHR")
    control.unlink()
    assert injector.reload() and not injector.settings.active
    with pytest.raises(ValueError):
        FaultSettings.from_mapping({"drop_rate": 2})


def test_proposal_round_trip_preserves_requested_power():
    proposal = AllocationProposal("TX", "ISB", 30.0, [Allocation("RWP", 12.0), Allocation("LHR", 18.0)],
                                  proposal_version=2)
    message = convert.proposal_to_pb(proposal, 123, 7, 9)
    back = convert.proposal_from_pb(message)
    assert back.requested_power_mw == 30.0
    assert back.proposal_version == 2
    assert [a.provider_node for a in back.allocations] == ["RWP", "LHR"]


def test_snapshot_round_trip():
    record = {"transaction_id": "TX", "state": "COMMITTED", "version": 4, "payload": {"a": 1}}
    assert convert.snapshot_from_pb(convert.snapshot_to_pb(record)) == record
    assert convert.snapshot_from_pb(convert.snapshot_to_pb(None)) is None

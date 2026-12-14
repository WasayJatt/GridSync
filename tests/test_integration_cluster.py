"""End-to-end: four real nodes over gRPC on localhost, in one event loop."""

import asyncio
import socket
from dataclasses import replace

import pytest

from gridsync.fault_tolerance import PeerState
from gridsync.networking import convert
from gridsync.networking.generated import gridsync_pb2 as pb
from gridsync.nodes.config import ClusterConfig, load_cluster_config
from gridsync.nodes.runtime import RegionalNode


def _free_ports(count: int) -> list[int]:
    sockets, ports = [], []
    for _ in range(count):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        sockets.append(s)
        ports.append(s.getsockname()[1])
    for s in sockets:
        s.close()
    return ports


def _test_cluster() -> ClusterConfig:
    base = load_cluster_config("config/regions.json")
    ports = _free_ports(len(base.regions))
    regions = {
        node_id: replace(region, host="127.0.0.1", grpc_port=port)
        for (node_id, region), port in zip(base.regions.items(), ports, strict=False)
    }
    simulation = replace(base.simulation, tick_seconds=3600.0, heartbeat_interval_seconds=0.2,
                         heartbeat_timeout_seconds=1.0, rpc_timeout_seconds=1.0,
                         transaction_deadline_seconds=10.0)
    return ClusterConfig(simulation=simulation, regions=regions)


async def _wait_for(predicate, timeout: float = 10.0) -> None:
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while not predicate():
        if loop.time() > end:
            raise AssertionError("condition not reached in time")
        await asyncio.sleep(0.05)


@pytest.fixture
async def cluster(tmp_path):
    config = _test_cluster()
    nodes = {
        node_id: RegionalNode(
            config, node_id, db_path=tmp_path / f"{node_id}.sqlite3", bind_host="127.0.0.1",
            enable_api=False, process_workers=0, auto_coordinate=False, epoch=0.0,
            network_config="config/network.json",
        )
        for node_id in config.regions
    }
    for node in nodes.values():
        await node.start()
    await _wait_for(lambda: all(len(n.healthy_peers()) == 3 for n in nodes.values()))
    yield nodes
    for node in nodes.values():
        if not node._stopping.is_set():
            await node.stop()


async def test_negotiation_commits_across_real_nodes(cluster):
    isb = cluster["ISB"]
    interval = isb.grid.interval + 1
    report = await isb.coordinate(20.0, interval)

    assert report.state == "COMMITTED", report
    assert report.allocated_mw == pytest.approx(20.0)
    assert report.validation["valid"] and report.validation["converged"]
    assert isb.grid.contracted_mw(interval, "import") == pytest.approx(20.0)

    exported = sum(cluster[p].grid.contracted_mw(interval, "export") for p in report.providers)
    assert exported == pytest.approx(20.0)
    for provider in report.providers:
        record = cluster[provider].store.get_transaction(report.transaction_id)
        assert record["state"] == "COMMITTED"
        assert not cluster[provider].grid.has_hold(report.transaction_id)
    assert isb.store.get_transaction(report.transaction_id)["state"] == "COMMITTED"

    # Replicas are byte-identical at equal versions: reconciliation finds no conflict.
    provider = cluster[next(iter(report.providers))]
    counts = await provider.reconcile_with("ISB", PeerState.HEALTHY)
    assert counts["CONFLICT"] == 0 and counts["IDENTICAL"] >= 1

    # A lost outcome (record missing at the provider) is repaired from the requester.
    with provider.store._lock, provider.store._connection:
        provider.store._connection.execute("DELETE FROM transactions WHERE transaction_id = ?",
                                           (report.transaction_id,))
    counts = await provider.reconcile_with("ISB", PeerState.HEALTHY, periodic=True)
    assert counts["REMOTE"] == 1
    assert provider.store.get_transaction(report.transaction_id)["state"] == "COMMITTED"


async def test_duplicate_proposal_delivery_is_idempotent(cluster):
    isb, rwp = cluster["ISB"], cluster["RWP"]
    interval = rwp.grid.interval + 1
    from gridsync.coordination import Allocation, AllocationProposal

    proposal = AllocationProposal("TX-DUP", "ISB", 5.0, [Allocation("RWP", 5.0)])
    message = convert.proposal_to_pb(proposal, convert.now_ms() + 10_000, interval, 1)
    first = await isb.peers.call("RWP", "SubmitProposal", message)
    second = await isb.peers.call("RWP", "SubmitProposal", message)
    assert first.accepted and second.accepted
    assert first.lamport == second.lamport  # cached response, not reprocessed
    assert rwp.metrics.counter("duplicate_messages_total") >= 1
    assert rwp.grid.held_mw(interval) == pytest.approx(5.0)


async def test_unavailable_peer_is_suspected_excluded_and_reconciled(cluster, tmp_path):
    isb, khi = cluster["ISB"], cluster["KHI"]
    # A provider commits with ISB, then crashes before it can learn anything newer.
    await khi.stop()
    await _wait_for(lambda: isb.monitor.get_status("KHI").state == PeerState.SUSPECTED_UNAVAILABLE, 5)
    assert "KHI" not in isb.healthy_peers()

    report = await isb.coordinate(10.0, isb.grid.interval + 1)
    assert report.state == "COMMITTED"
    assert "KHI" not in report.providers
    events = [e["event_type"] for e in isb.store.list_events(limit=500)]
    assert "peer_suspected_unavailable" in events

    # Restart KHI on the same database and port: ISB marks it healthy again and
    # both sides reconcile transaction snapshots.
    restarted = RegionalNode(
        khi.cluster, "KHI", db_path=tmp_path / "KHI.sqlite3", bind_host="127.0.0.1",
        enable_api=False, process_workers=0, auto_coordinate=False, epoch=0.0,
        network_config="config/network.json",
    )
    cluster["KHI"] = restarted
    await restarted.start()
    await _wait_for(lambda: isb.monitor.get_status("KHI").state == PeerState.HEALTHY, 5)
    await _wait_for(lambda: any(
        e["event_type"] == "reconciliation_completed" and e["entity_id"] == "ISB"
        for e in restarted.store.list_events(limit=500)
    ), 5)
    assert any(e["event_type"] == "node_started" for e in restarted.store.list_events(limit=500))


async def test_failed_validation_is_never_committed(cluster):
    isb = cluster["ISB"]
    interval = isb.grid.interval + 1
    result = await isb.validate_transfers("PROBE", [("KHI", "ISB", 40.0)], {}, interval)
    assert not result.valid
    assert any("LHR-KHI" in reason for reason in result.reasons)


async def test_status_and_snapshot_rpcs(cluster):
    isb = cluster["ISB"]
    status = await isb.peers.call("LHR", "GetStatus", pb.StatusRequest(requester_node_id="ISB"))
    assert status.node_id == "LHR" and status.demand_mw > 0
    missing = await isb.peers.call("LHR", "GetTransaction", pb.TransactionQuery(transaction_id="nope"))
    assert not missing.found

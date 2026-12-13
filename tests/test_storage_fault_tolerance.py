from gridsync.fault_tolerance import (
    PeerMonitor,
    PeerState,
    reconcile_and_store_transaction,
    reconcile_transaction_records,
)
from gridsync.storage import SQLiteStore


def test_sqlite_store_round_trips_and_rejects_stale_transaction_versions():
    with SQLiteStore(":memory:") as store:
        store.save_node_state("ISB", {"generation_mw": 100.0, "demand_mw": 90.0})
        assert store.get_node_state("ISB")["payload"]["generation_mw"] == 100.0

        assert store.save_transaction("TX-1", "PROPOSED", {"value": 1}, version=2)
        assert store.save_transaction("TX-1", "COMMITTED", {"value": 2}, version=3)
        assert not store.save_transaction("TX-1", "PROPOSED", {"value": 0}, version=1)
        assert not store.save_transaction("TX-1", "REJECTED", {"value": 3}, version=3)
        record = store.get_transaction("TX-1")
        assert record["state"] == "COMMITTED"
        assert record["version"] == 3

        store.append_event("transaction_committed", "TX-1", {"node": "ISB"})
        assert store.list_events()[0]["entity_id"] == "TX-1"


def test_peer_monitor_marks_timeout_as_suspected_and_recovers_on_heartbeat():
    monitor = PeerMonitor(timeout_seconds=5)
    monitor.register_peer("RWP")
    healthy = monitor.heartbeat("RWP", received_at_monotonic=10.0)
    assert healthy.state == PeerState.HEALTHY
    changed = monitor.check_timeouts(now_monotonic=16.0)
    assert changed[0].state == PeerState.SUSPECTED_UNAVAILABLE
    recovered = monitor.heartbeat("RWP", received_at_monotonic=17.0)
    assert recovered.state == PeerState.HEALTHY


def test_reconciliation_uses_version_and_exposes_equal_version_conflict():
    local = {"version": 4, "state": "PROPOSED", "payload": {"x": 1}}
    remote = {"version": 5, "state": "COMMITTED", "payload": {"x": 2}}
    chosen = reconcile_transaction_records(local, remote)
    assert chosen.decision == "REMOTE"
    assert chosen.selected_record == remote

    conflict = reconcile_transaction_records(
        local,
        {"version": 4, "state": "REJECTED", "payload": {"x": 1}},
    )
    assert conflict.decision == "CONFLICT"
    assert conflict.selected_record is None


def test_reconciliation_restores_newer_peer_snapshot_without_silent_conflict():
    with SQLiteStore(":memory:") as store:
        store.save_transaction("TX-2", "PROPOSED", {"stage": "local"}, version=1)
        remote = {
            "transaction_id": "TX-2",
            "state": "COMMITTED",
            "version": 2,
            "payload": {"stage": "remote"},
        }
        result = reconcile_and_store_transaction(store, "TX-2", remote)
        assert result.decision == "REMOTE"
        assert store.get_transaction("TX-2")["state"] == "COMMITTED"
        assert store.list_events()[0]["event_type"] == "transaction_recovered_from_peer"

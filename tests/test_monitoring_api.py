from fastapi.testclient import TestClient

from gridsync.monitoring.api import create_app
from gridsync.storage import SQLiteStore


def test_monitoring_api_returns_persisted_state():
    store = SQLiteStore(":memory:")
    store.save_node_state(
        "ISB",
        {
            "generation_mw": 100.0,
            "demand_mw": 95.0,
            "battery_energy_mwh": 20.0,
            "power_balance_mw": 5.0,
            "status": "HEALTHY",
        },
    )
    store.save_peer_status("RWP", "HEALTHY", last_seen=123.0)
    store.save_transaction("TX-1", "COMMITTED", {"requesting_node": "ISB"}, version=2)
    store.append_event("transaction_committed", "TX-1", {"version": 2})

    with TestClient(create_app(store)) as client:
        assert client.get("/health").status_code == 200
        nodes = client.get("/api/v1/nodes").json()["nodes"]
        assert nodes[0]["node_id"] == "ISB"
        assert nodes[0]["generation_mw"] == 100.0
        assert client.get("/api/v1/summary").json()["committed_transaction_count"] == 1
        assert client.get("/api/v1/transactions").json()["transactions"][0]["state"] == "COMMITTED"
        assert client.get("/api/v1/peers").json()["peers"][0]["peer_id"] == "RWP"
        assert client.get("/api/v1/events").json()["events"][0]["event_type"] == "transaction_committed"
    store.close()

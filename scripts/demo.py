"""Scripted end-to-end demonstration (proposal deliverable 10).

    python scripts/demo.py [--tick 3]

1. Starts four regional node processes.
2. Shows shortage detection, negotiation, electrical validation and commitment.
3. Crashes RWP, shows suspicion and exclusion, restarts it, shows reconciliation.
4. Prints where to look on the dashboard.

Open the dashboard (cd dashboard && npm run dev) beforehand to watch it live.
"""

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from scripts.run_cluster import start_nodes, stop_nodes  # noqa: E402

NODES = ["ISB", "RWP", "LHR", "KHI"]
API = {"ISB": 8001, "RWP": 8002, "LHR": 8003, "KHI": 8004}


def get(node: str, path: str):
    with urllib.request.urlopen(f"http://127.0.0.1:{API[node]}{path}", timeout=3) as response:
        return json.loads(response.read())


def step(title: str) -> None:
    print(f"\n\033[1;33m== {title}\033[0m", flush=True)


def wait(seconds: float, label: str) -> None:
    print(f"   … {label} ({seconds:.0f}s)", flush=True)
    time.sleep(seconds)


def show_transactions(limit: int = 4) -> None:
    rows = {}
    for node in NODES:
        try:
            for tx in get(node, f"/api/v1/transactions?limit={limit}")["transactions"]:
                if tx["transaction_id"] not in rows or tx["version"] > rows[tx["transaction_id"]]["version"]:
                    rows[tx["transaction_id"]] = tx
        except OSError:
            pass
    for tx in sorted(rows.values(), key=lambda t: t["updated_at"], reverse=True)[:limit]:
        p = tx["payload"]
        providers = ", ".join(f"{a['provider_node']} {a['allocated_power_mw']:.1f}" for a in p.get("allocations", []))
        print(f"   {tx['transaction_id']:<22} {p.get('requesting_node')} ← [{providers}] MW  "
              f"{tx['state']} (v{tx['version']})")


def publish_benchmark(db_path: Path) -> None:
    """Re-publish measured speedups (results/parallel_benchmark.csv) for the dashboard panel."""
    import csv

    from gridsync.storage import SQLiteStore

    source = ROOT / "results" / "parallel_benchmark.csv"
    if not source.exists():
        return
    with source.open(encoding="utf-8") as handle:
        rows = [
            {**row, **{k: float(row[k]) for k in ("speedup", "efficiency", "sequential_median_s", "parallel_median_s")},
             "processes": int(row["processes"])}
            for row in csv.DictReader(handle)
        ]
    with SQLiteStore(db_path) as store:
        store.append_metric_snapshot("benchmark", {"rows": rows})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tick", type=float, default=3.0)
    args = parser.parse_args()
    data = ROOT / "data"
    for node in NODES:
        for suffix in ("", "-wal", "-shm"):
            (data / f"{node}.sqlite3{suffix}").unlink(missing_ok=True)
    publish_benchmark(data / "ISB.sqlite3")
    env = {"GRIDSYNC_TICK_SECONDS": str(args.tick), "GRIDSYNC_EPOCH": str(time.time())}

    step("1. Starting four independent regional node processes")
    procs = start_nodes(NODES, None, env, data, "json", quiet=True)
    try:
        wait(6, "nodes exchange heartbeats")
        for node in NODES:
            s = get(node, "/api/v1/nodes")["nodes"][0]
            peers = get(node, "/api/v1/summary")["healthy_peer_count"]
            print(f"   {node}: G={s['generation_mw']:.0f} D={s['demand_mw']:.0f} MW, "
                  f"battery {s['state_of_charge'] * 100:.0f}%, healthy peers {peers}/3")

        step("2. Shortage detection → negotiation → pandapower validation → commit")
        wait(4 * args.tick, "a few simulated hours")
        show_transactions()
        validation = next(iter(get("ISB", "/api/v1/validations?limit=1")["validations"]), None)
        if validation:
            loading = ", ".join(f"{k} {v:.0f}%" for k, v in validation["line_loading_percent"].items())
            print(f"   latest validation: valid={validation['valid']} · line loading: {loading}")

        step("3. Crashing RWP (hard kill, no graceful shutdown)")
        dict(procs)["RWP"].kill()
        killed = time.time()
        wait(5.5, "waiting for the heartbeat timeout")
        peer = next(p for p in get("ISB", "/api/v1/peers")["peers"] if p["peer_id"] == "RWP")
        print(f"   ISB now sees RWP as {peer['status']} after {time.time() - killed:.1f}s; "
              "it is excluded from new transactions")
        wait(2 * args.tick, "ISB keeps coordinating with the remaining peers")
        show_transactions(3)

        step("4. Restarting RWP: state recovery and snapshot reconciliation")
        procs.extend(start_nodes(["RWP"], None, env, data, "json", quiet=True, active=NODES))
        wait(6, "RWP rejoins")
        events = get("RWP", "/api/v1/events?limit=100")["events"]
        for e in reversed(events):
            if e["event_type"] in {"node_started", "reconciliation_completed"}:
                d = e["details"]
                extra = (f"restored_state={d.get('restored_state')}" if e["event_type"] == "node_started"
                         else f"with {e['entity_id']}: identical={d.get('IDENTICAL')} recovered={d.get('REMOTE')} "
                              f"conflicts={d.get('CONFLICT')} in {d.get('duration_ms', 0):.0f} ms")
                print(f"   {e['event_type']}: {extra}")
        peer = next(p for p in get("ISB", "/api/v1/peers")["peers"] if p["peer_id"] == "RWP")
        print(f"   ISB sees RWP as {peer['status']} again")

        step("5. Communication metrics (ISB)")
        metrics = get("ISB", "/api/v1/metrics")["communication"] or {}
        for method, stats in metrics.get("latency_ms", {}).items():
            print(f"   {method:<24} p50 {stats['p50']:7.1f} ms   p95 {stats['p95']:7.1f} ms   n={stats['count']}")
        print("\nDashboard: http://localhost:3000 (topology, transactions, validations, peer matrix, speedup)")
        input("\nPress Enter to stop the cluster…")
    except KeyboardInterrupt:
        pass
    finally:
        stop_nodes(procs)
    return 0


if __name__ == "__main__":
    sys.exit(main())

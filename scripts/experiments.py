"""Evaluation experiments from proposal section 8, run against real node processes.

    python scripts/experiments.py scaling       # 8.1 node scaling (1, 2, 4 nodes) + 8.3 communication
    python scripts/experiments.py coordination  # 8.4 shortage/surplus scenarios (demand scale)
    python scripts/experiments.py faults        # 8.5 crash detection, recovery, reconciliation, message loss
    python scripts/experiments.py all --duration 40 --repeats 3

Each run starts fresh node databases under results/runs/, lets the cluster work for
--duration seconds, stops it and reads every node's SQLite store. CSV files and a
Markdown summary are written to results/. Numbers are measurements on this machine.
"""

import argparse
import csv
import json
import shutil
import sqlite3
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from scripts.run_cluster import start_nodes, stop_nodes  # noqa: E402

RESULTS = ROOT / "results"
ALL_NODES = ["ISB", "RWP", "LHR", "KHI"]


# ----- helpers ---------------------------------------------------------------
def ts(value: str) -> float:
    return datetime.fromisoformat(value).timestamp()


def read_db(path: Path) -> dict:
    if not path.exists():
        return {"events": [], "transactions": [], "metrics": None}
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    events = [
        {"type": r["event_type"], "entity": r["entity_id"], "details": json.loads(r["details_json"]),
         "t": ts(r["timestamp"])}
        for r in db.execute("SELECT * FROM events ORDER BY id")
    ]
    transactions = [
        {"transaction_id": r["transaction_id"], "state": r["state"], "version": r["version"],
         "payload": json.loads(r["payload_json"])}
        for r in db.execute("SELECT transaction_id, state, version, payload_json FROM transactions")
    ]
    row = db.execute("SELECT payload_json FROM metric_snapshots WHERE kind='communication' ORDER BY id DESC LIMIT 1").fetchone()
    db.close()
    return {"events": events, "transactions": transactions, "metrics": json.loads(row[0]) if row else None}


def run_cluster(nodes, duration, run_dir: Path, tick: float, extra_env=None, during=None):
    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True)
    env = {"GRIDSYNC_TICK_SECONDS": str(tick), "GRIDSYNC_EPOCH": str(time.time()),
           "GRIDSYNC_FAULTS_DIR": str(run_dir / "faults"), **(extra_env or {})}
    procs = start_nodes(nodes, None, env, run_dir, "json", quiet=True)
    try:
        if during:
            during(procs, env, run_dir)
        else:
            time.sleep(duration)
    finally:
        stop_nodes(procs)
    return {n: read_db(run_dir / f"{n}.sqlite3") for n in nodes}


def negotiation_reports(dbs) -> list[dict]:
    return [e["details"] for db in dbs.values() for e in db["events"] if e["type"] == "negotiation_finished"]


def replica_consistency(dbs) -> tuple[int, int]:
    """(consistent, total) provider copies of each requester's terminal transactions."""
    by_node = {n: {t["transaction_id"]: t for t in db["transactions"]} for n, db in dbs.items()}
    consistent = total = 0
    for node, records in by_node.items():
        for tx in records.values():
            if tx["payload"].get("requesting_node") != node:
                continue
            for allocation in tx["payload"].get("allocations", []):
                provider = allocation["provider_node"]
                if provider not in by_node:
                    continue
                total += 1
                copy = by_node[provider].get(tx["transaction_id"])
                consistent += int(bool(copy) and copy["version"] == tx["version"] and copy["state"] == tx["state"])
    return consistent, total


def summarise(values: list[float]) -> tuple[float, float, float]:
    if not values:
        return 0.0, 0.0, 0.0
    sd = statistics.stdev(values) if len(values) > 1 else 0.0
    return statistics.mean(values), statistics.median(values), sd


def write_csv(name: str, rows: list[dict]) -> Path:
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / name
    if rows:
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    return path


def md_table(rows: list[dict], columns: list[str]) -> str:
    def cell(v):
        return f"{v:.3f}" if isinstance(v, float) else str(v)
    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    lines += ["| " + " | ".join(cell(r.get(c, "")) for c in columns) + " |" for r in rows]
    return "\n".join(lines)


# ----- 8.1 + 8.3 -------------------------------------------------------------
def experiment_scaling(args) -> str:
    rows, comm_rows = [], []
    for count in (1, 2, 4):
        nodes = ALL_NODES[:1] + ["LHR", "RWP", "KHI"][: count - 1]
        for rep in range(args.repeats):
            dbs = run_cluster(nodes, args.duration, RESULTS / "runs" / f"scaling-{count}-{rep}", args.tick)
            reports = [r for r in negotiation_reports(dbs) if r.get("transaction_id")]
            durations = [r["duration_ms"] for r in reports]
            committed = [r for r in reports if r["state"] == "COMMITTED"]
            sent = sum((db["metrics"] or {}).get("counters", {}).get("messages_sent_total", 0) for db in dbs.values())
            negotiation_msgs = sum(
                (db["metrics"] or {}).get("counters", {}).get(f"sent.{m}", 0)
                for db in dbs.values() for m in ("RequestEnergy", "SubmitProposal", "NotifyOutcome")
            )
            mean, median, sd = summarise(durations)
            rows.append({
                "nodes": count, "repeat": rep, "negotiations": len(negotiation_reports(dbs)),
                "transactions": len(reports), "committed": len(committed),
                "coordination_mean_ms": mean, "coordination_median_ms": median, "coordination_sd_ms": sd,
                "messages_total": sent,
                "negotiation_messages_per_txn": negotiation_msgs / len(reports) if reports else 0.0,
                "mw_allocated": sum(r["allocated_mw"] for r in committed),
            })
            for node, db in dbs.items():
                for method, stats in ((db["metrics"] or {}).get("latency_ms") or {}).items():
                    comm_rows.append({"nodes": count, "repeat": rep, "node": node, "method": method, **stats})
            counters = {k: sum((db["metrics"] or {}).get("counters", {}).get(k, 0) for db in dbs.values())
                        for k in ("rpc_failures_total", "rpc_timeouts_total", "rpc_retries_total",
                                  "duplicate_messages_total")}
            rows[-1].update(counters)
            print(f"scaling nodes={count} rep={rep}: {rows[-1]}", flush=True)
    write_csv("scaling.csv", rows)
    write_csv("communication_latency.csv", comm_rows)
    agg = []
    for count in (1, 2, 4):
        subset = [r for r in rows if r["nodes"] == count]
        agg.append({
            "nodes": count,
            "transactions/run": statistics.mean(r["transactions"] for r in subset),
            "committed/run": statistics.mean(r["committed"] for r in subset),
            "coord median ms": statistics.mean(r["coordination_median_ms"] for r in subset),
            "msgs per txn": statistics.mean(r["negotiation_messages_per_txn"] for r in subset),
            "rpc failures": statistics.mean(r["rpc_failures_total"] for r in subset),
        })
    latency = {}
    for r in comm_rows:
        if r["nodes"] == 4 and r["count"]:
            latency.setdefault(r["method"], []).append(r)
    lat_rows = [{"method": m, "p50 ms": statistics.mean(x["p50"] for x in v),
                 "p95 ms": statistics.mean(x["p95"] for x in v)} for m, v in sorted(latency.items())]
    return ("## 8.1 Node scaling\n\n" + md_table(agg, list(agg[0])) +
            "\n\nWith one node there are no peers, so no transaction can be formed (NO_OFFERS).\n\n"
            "## 8.3 Communication latency (4 nodes)\n\n" + md_table(lat_rows, ["method", "p50 ms", "p95 ms"]))


# ----- 8.4 -------------------------------------------------------------------
def experiment_coordination(args) -> str:
    rows = []
    for scale in (0.9, 1.0, 1.1, 1.2):
        for rep in range(args.repeats):
            dbs = run_cluster(ALL_NODES, args.duration, RESULTS / "runs" / f"coord-{scale}-{rep}", args.tick,
                              {"GRIDSYNC_DEMAND_SCALE": str(scale)})
            reports = negotiation_reports(dbs)
            states = [r["state"] for r in reports]
            failed_validations = sum(
                1 for db in dbs.values() for e in db["events"]
                if e["type"] == "validation_failed"
            )
            exports = {n: sum(r["providers"].get(n, 0) for r in reports if r["state"] == "COMMITTED") for n in ALL_NODES}
            rows.append({
                "demand_scale": scale, "repeat": rep, "negotiations": len(reports),
                "committed": states.count("COMMITTED"), "rejected": states.count("REJECTED"),
                "validation_failed": states.count("VALIDATION_FAILED"), "aborted": states.count("ABORTED"),
                "no_offers": states.count("NO_OFFERS"), "adjusted": sum(1 for r in reports if r.get("adjusted")),
                "validation_failed_events": failed_validations,
                "mw_requested": sum(r["requested_mw"] for r in reports),
                "mw_allocated": sum(r["allocated_mw"] for r in reports if r["state"] == "COMMITTED"),
                "mw_unmet": sum(r["unmet_mw"] for r in reports),
                "median_coordination_ms": summarise([r["duration_ms"] for r in reports if r.get("transaction_id")])[1],
                **{f"export_{n}_mw": v for n, v in exports.items()},
            })
            print(f"coordination scale={scale} rep={rep}: {rows[-1]}", flush=True)
    write_csv("coordination.csv", rows)
    agg = []
    for scale in (0.9, 1.0, 1.1, 1.2):
        s = [r for r in rows if r["demand_scale"] == scale]
        req = sum(r["mw_requested"] for r in s)
        agg.append({
            "demand x": scale,
            "negotiations": statistics.mean(r["negotiations"] for r in s),
            "committed": statistics.mean(r["committed"] for r in s),
            "validation failed": statistics.mean(r["validation_failed"] for r in s),
            "adjusted": statistics.mean(r["adjusted"] for r in s),
            "no offers": statistics.mean(r["no_offers"] for r in s),
            "coverage %": 100.0 * sum(r["mw_allocated"] for r in s) / req if req else 0.0,
        })
    return "## 8.4 Energy coordination under shortage scenarios\n\n" + md_table(agg, list(agg[0]))


# ----- 8.5 -------------------------------------------------------------------
def experiment_faults(args) -> str:
    rows = []
    for rep in range(args.repeats):
        marks = {}

        def during(procs, env, run_dir, marks=marks):
            time.sleep(args.warmup)
            victim = dict(procs)["RWP"]
            marks["killed"] = time.time()
            victim.kill()  # crash, no graceful shutdown
            time.sleep(args.down)
            marks["restarted"] = time.time()
            procs.extend(start_nodes(["RWP"], None, {**env}, run_dir, "json", quiet=True,
                                     active=ALL_NODES))
            time.sleep(args.after)
            # Message loss: drop 30 % of requests received by LHR for a while.
            (run_dir / "faults").mkdir(exist_ok=True)
            (run_dir / "faults" / "LHR.json").write_text(json.dumps({"drop_rate": 0.3}))
            marks["loss_start"] = time.time()
            time.sleep(args.loss)
            (run_dir / "faults" / "LHR.json").unlink()
            marks["loss_end"] = time.time()
            time.sleep(12)  # allow anti-entropy (10 s) to repair outcomes lost during the drop window

        dbs = run_cluster(ALL_NODES, 0, RESULTS / "runs" / f"faults-{rep}", args.tick,
                          {"GRIDSYNC_DEMAND_SCALE": str(args.fault_demand_scale)}, during=during)
        detection, recovery, reconciliation = [], [], []
        for node in ("ISB", "LHR", "KHI"):
            ev = dbs[node]["events"]
            suspected = [e for e in ev if e["type"] == "peer_suspected_unavailable" and e["entity"] == "RWP"
                         and e["t"] >= marks["killed"]]
            available = [e for e in ev if e["type"] == "peer_available" and e["entity"] == "RWP"
                         and e["t"] >= marks["restarted"]]
            if suspected:
                detection.append(suspected[0]["t"] - marks["killed"])
            if available:
                recovery.append(available[0]["t"] - marks["restarted"])
        recon = [e for db in dbs.values() for e in db["events"]
                 if e["type"] == "reconciliation_completed" and e["t"] >= marks["restarted"]]
        reconciliation = [e["details"]["duration_ms"] for e in recon if not e["details"].get("periodic")]
        conflicts = sum(e["details"].get("CONFLICT", 0) for e in recon)
        recovered = sum(e["details"].get("REMOTE", 0) for e in recon)
        consistent, replicas = replica_consistency(dbs)
        reports = negotiation_reports(dbs)
        in_loss = [r for db in dbs.values() for e in db["events"] if e["type"] == "negotiation_finished"
                   and marks["loss_start"] <= e["t"] <= marks["loss_end"] for r in [e["details"]]]
        drops = sum((db["metrics"] or {}).get("counters", {}).get("injected_drops_total", 0) for db in dbs.values())
        retries = sum((db["metrics"] or {}).get("counters", {}).get("rpc_retries_total", 0) for db in dbs.values())
        non_terminal = sum(1 for db in dbs.values() for t in db["transactions"]
                           if t["state"] not in {"COMMITTED", "REJECTED", "EXPIRED", "VALIDATION_FAILED", "ABORTED"})
        rows.append({
            "repeat": rep,
            "detection_mean_s": summarise(detection)[0], "detection_max_s": max(detection, default=0.0),
            "recovery_mean_s": summarise(recovery)[0],
            "reconciliation_mean_ms": summarise(reconciliation)[0],
            "snapshots_recovered": recovered, "conflicts": conflicts,
            "negotiations": len(reports), "committed": sum(r["state"] == "COMMITTED" for r in reports),
            "loss_window_negotiations": len(in_loss),
            "loss_window_committed": sum(r["state"] == "COMMITTED" for r in in_loss),
            "injected_drops": drops, "rpc_retries": retries, "stuck_non_terminal": non_terminal,
            "replica_consistency_pct": 100.0 * consistent / replicas if replicas else 100.0,
        })
        print(f"faults rep={rep}: {rows[-1]}", flush=True)
    write_csv("fault_tolerance.csv", rows)
    agg = [{k: statistics.mean(r[k] for r in rows) for k in rows[0] if k != "repeat"}]
    return ("## 8.5 Fault tolerance (RWP crash + restart, then 30% message loss at LHR; demand x1.05)\n\n" +
            md_table(agg, list(agg[0])) +
            "\n\nDetection time is bounded by the heartbeat timeout; a timeout is suspected "
            "unavailability, not proof of failure.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("experiment", choices=["scaling", "coordination", "faults", "all"])
    parser.add_argument("--duration", type=float, default=30.0)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--tick", type=float, default=2.0)
    parser.add_argument("--warmup", type=float, default=10.0)
    parser.add_argument("--down", type=float, default=8.0)
    parser.add_argument("--after", type=float, default=12.0)
    parser.add_argument("--loss", type=float, default=20.0, help="seconds of 30% message loss")
    parser.add_argument("--fault-demand-scale", type=float, default=1.05,
                        help="mild stress so negotiations continue through the loss window")
    args = parser.parse_args()
    chosen = ["scaling", "coordination", "faults"] if args.experiment == "all" else [args.experiment]
    sections = {"scaling": experiment_scaling, "coordination": experiment_coordination, "faults": experiment_faults}
    parts = [sections[name](args) for name in chosen]
    header = (f"# GridSync experiment results\n\nGenerated {datetime.now().isoformat(timespec='seconds')} · "
              f"duration {args.duration}s · repeats {args.repeats} · tick {args.tick}s\n\n")
    out = RESULTS / f"EXPERIMENTS_{args.experiment}.md"
    out.write_text(header + "\n\n".join(parts) + "\n", encoding="utf-8")
    print(f"\nWrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Start GridSync regional nodes as independent processes on this machine.

    python scripts/run_cluster.py                        # all four nodes
    python scripts/run_cluster.py --nodes ISB,LHR        # scaling experiments (1, 2, 4 nodes)
    python scripts/run_cluster.py --fresh --tick 3       # wipe local databases, 3 s per sim hour
    python scripts/run_cluster.py --duration 60          # stop automatically

Each node gets its own SQLite file (data/<ID>.sqlite3), gRPC port and monitoring
API port from config/regions.json. All nodes share one simulation epoch.
"""

import argparse
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gridsync.nodes.config import load_cluster_config  # noqa: E402

COLORS = ["\033[36m", "\033[33m", "\033[35m", "\033[32m", "\033[34m", "\033[31m"]
RESET = "\033[0m"


def _pump(prefix: str, stream) -> None:
    for line in iter(stream.readline, ""):
        sys.stdout.write(f"{prefix} {line}")
        sys.stdout.flush()


def start_nodes(node_ids, config_path, extra_env, data_dir: Path, log_format: str,
                quiet: bool = False, active=None):
    """Start node processes. `active` lists every node in the experiment (defaults to node_ids)."""
    epoch = extra_env.get("GRIDSYNC_EPOCH") or str(time.time())
    active_ids = list(active or node_ids)
    processes = []
    for index, node_id in enumerate(node_ids):
        env = os.environ.copy()
        env.update(extra_env)
        env.update({
            "GRIDSYNC_EPOCH": epoch,
            "GRIDSYNC_LOG_FORMAT": log_format,
            "PYTHONPATH": str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", ""),
            "PYTHONUNBUFFERED": "1",
        })
        cmd = [sys.executable, "-m", "gridsync.nodes", "--id", node_id,
               "--active", ",".join(active_ids), "--db", str(data_dir / f"{node_id}.sqlite3")]
        if config_path:
            cmd += ["--config", config_path]
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        output = subprocess.DEVNULL if quiet else subprocess.PIPE
        proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=output, stderr=subprocess.STDOUT,
                                text=True, bufsize=1, **kwargs)
        if not quiet:
            prefix = f"{COLORS[index % len(COLORS)]}[{node_id}]{RESET}"
            threading.Thread(target=_pump, args=(prefix, proc.stdout), daemon=True).start()
        processes.append((node_id, proc))
    return processes


def stop_nodes(processes, timeout: float = 10.0) -> None:
    for _node_id, proc in processes:
        if proc.poll() is None:
            if os.name == "nt":
                proc.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                proc.send_signal(signal.SIGINT)
    deadline = time.time() + timeout
    for _node_id, proc in processes:
        try:
            proc.wait(timeout=max(0.1, deadline - time.time()))
        except subprocess.TimeoutExpired:
            proc.kill()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--nodes", default=None, help="comma-separated node ids (default: all)")
    parser.add_argument("--config", default=None)
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--fresh", action="store_true", help="delete existing node databases first")
    parser.add_argument("--tick", type=float, default=None, help="wall seconds per simulated hour")
    parser.add_argument("--demand-scale", type=float, default=None)
    parser.add_argument("--duration", type=float, default=None, help="stop after N seconds")
    parser.add_argument("--log-format", default="text", choices=["text", "json"])
    args = parser.parse_args()

    cluster = load_cluster_config(args.config)
    node_ids = args.nodes.split(",") if args.nodes else list(cluster.regions)
    for node_id in node_ids:
        cluster.region(node_id)
    data_dir = (ROOT / args.data_dir).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    if args.fresh:
        for node_id in node_ids:
            for suffix in ("", "-wal", "-shm"):
                (data_dir / f"{node_id}.sqlite3{suffix}").unlink(missing_ok=True)

    extra_env = {}
    if args.tick:
        extra_env["GRIDSYNC_TICK_SECONDS"] = str(args.tick)
    if args.demand_scale:
        extra_env["GRIDSYNC_DEMAND_SCALE"] = str(args.demand_scale)

    processes = start_nodes(node_ids, args.config, extra_env, data_dir, args.log_format)
    apis = ", ".join(f"{n}=http://127.0.0.1:{cluster.region(n).api_port}" for n in node_ids)
    print(f"Started {len(processes)} node(s). Monitoring APIs: {apis}. Press Ctrl+C to stop.", flush=True)
    try:
        started = time.time()
        while True:
            time.sleep(0.5)
            if args.duration and time.time() - started >= args.duration:
                break
            dead = [(n, p.returncode) for n, p in processes if p.poll() is not None]
            if len(dead) == len(processes):
                print(f"All nodes exited: {dead}")
                break
    except KeyboardInterrupt:
        pass
    finally:
        print("Stopping nodes...", flush=True)
        stop_nodes(processes)
    return 0


if __name__ == "__main__":
    sys.exit(main())

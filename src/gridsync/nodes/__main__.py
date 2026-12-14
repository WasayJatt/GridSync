"""Run one regional node: python -m gridsync.nodes --id ISB"""

import argparse
import asyncio
import signal
import sys

from gridsync.logging_setup import configure_logging

from .config import load_cluster_config
from .runtime import RegionalNode


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="GridSync regional node")
    parser.add_argument("--id", required=True, help="node_id from the config, e.g. ISB")
    parser.add_argument("--config", default=None, help="path to regions.json")
    parser.add_argument("--db", default=None, help="SQLite path (default data/<ID>.sqlite3)")
    parser.add_argument("--active", default=None,
                        help="comma-separated node ids running in this experiment (default: all peers)")
    parser.add_argument("--bind", default=None, help="bind host (default 0.0.0.0 or GRIDSYNC_BIND)")
    parser.add_argument("--no-api", action="store_true", help="do not start the monitoring API")
    parser.add_argument("--no-coordinate", action="store_true", help="never initiate negotiations")
    return parser.parse_args(argv)


async def amain(args) -> None:
    cluster = load_cluster_config(args.config)
    active = set(args.active.split(",")) if args.active else None
    node = RegionalNode(
        cluster, args.id, db_path=args.db, active_nodes=active, bind_host=args.bind,
        enable_api=not args.no_api, auto_coordinate=not args.no_coordinate,
    )
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    signals = [signal.SIGINT, signal.SIGTERM]
    if hasattr(signal, "SIGBREAK"):  # Windows CTRL_BREAK_EVENT from run_cluster.py
        signals.append(signal.SIGBREAK)
    for sig in signals:
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):  # Windows
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop.set))
    await node.start()
    try:
        await stop.wait()
    finally:
        await node.stop()


def main(argv=None) -> int:
    args = parse_args(argv)
    configure_logging(args.id)
    try:
        asyncio.run(amain(args))
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

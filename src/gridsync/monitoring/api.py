"""Read-only monitoring API. It never issues allocation decisions or commits.

Each regional node embeds this API (on its api_port) over its own SQLite store.
It can also run standalone over a node's database:

    GRIDSYNC_DB_PATH=data/ISB.sqlite3 uvicorn gridsync.monitoring.api:app --port 8000
"""

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from gridsync.storage import SQLiteStore


def _summary(store: SQLiteStore) -> dict:
    nodes = store.list_node_states()
    peers = store.list_peer_status()
    transactions = store.list_transactions(limit=1000)
    validations = store.list_validation_results(limit=1000)
    return {
        "node_count": len(nodes),
        "peer_count": len(peers),
        "healthy_peer_count": sum(peer["status"] == "HEALTHY" for peer in peers),
        "suspected_unavailable_peer_count": sum(
            peer["status"] == "SUSPECTED_UNAVAILABLE" for peer in peers
        ),
        "transaction_count": len(transactions),
        "committed_transaction_count": sum(item["state"] == "COMMITTED" for item in transactions),
        "failed_validation_count": sum(not v["valid"] for v in validations),
    }


def create_app(store: SQLiteStore | None = None, context: dict | None = None) -> FastAPI:
    owns_store = store is None
    database_path = os.getenv("GRIDSYNC_DB_PATH", "data/gridsync-monitoring.sqlite3")
    active_store = store or SQLiteStore(Path(database_path))
    node_context = dict(context or {})

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        if owns_store:
            active_store.close()

    app = FastAPI(
        title="GridSync Monitoring API",
        version="0.3.0",
        description="Read-only monitoring endpoints for regional simulation nodes.",
        lifespan=lifespan,
    )
    origins = [
        origin.strip()
        for origin in os.getenv(
            "GRIDSYNC_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
        ).split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["GET"],
        allow_headers=["*"],
    )
    app.state.store = active_store

    @app.get("/health")
    async def health():
        try:
            active_store.list_node_states()
            return {"status": "ok", "storage": "available", "service": "gridsync-monitoring",
                    "node_id": node_context.get("node_id")}
        except Exception as exc:
            raise HTTPException(status_code=503, detail="Storage unavailable") from exc

    @app.get("/api/v1/node")
    async def node_info():
        return {"node": node_context}

    @app.get("/api/v1/summary")
    async def summary():
        return _summary(active_store)

    @app.get("/api/v1/nodes")
    async def list_nodes():
        return {"nodes": active_store.list_node_states()}

    @app.get("/api/v1/history")
    async def history(node_id: str | None = Query(default=None, max_length=40),
                      limit: int = Query(default=200, ge=1, le=2000)):
        return {"history": active_store.list_node_history(node_id, limit)}

    @app.get("/api/v1/transactions")
    async def list_transactions(
        state: str | None = Query(default=None, max_length=40),
        limit: int = Query(default=100, ge=1, le=1000),
    ):
        return {"transactions": active_store.list_transactions(state=state, limit=limit)}

    @app.get("/api/v1/peers")
    async def list_peers():
        return {"peers": active_store.list_peer_status()}

    @app.get("/api/v1/events")
    async def list_events(limit: int = Query(default=100, ge=1, le=1000)):
        return {"events": active_store.list_events(limit=limit)}

    @app.get("/api/v1/validations")
    async def list_validations(limit: int = Query(default=50, ge=1, le=1000)):
        return {"validations": active_store.list_validation_results(limit=limit)}

    @app.get("/api/v1/metrics")
    async def metrics():
        return {
            "communication": active_store.latest_metric_snapshot("communication"),
            "benchmarks": active_store.list_metric_snapshots("benchmark", limit=20),
        }

    @app.get("/api/v1/topology")
    async def topology():
        network = node_context.get("network") or {}
        latest = next(iter(active_store.list_validation_results(limit=1)), None)
        return {
            "network": network,
            "line_loading_percent": (latest or {}).get("line_loading_percent", {}),
            "bus_vm_pu": (latest or {}).get("bus_vm_pu", {}),
            "nodes": active_store.list_node_states(),
            "peers": active_store.list_peer_status(),
        }

    @app.get("/api/v1/stream")
    async def stream(request: Request, interval: float = Query(default=2.0, ge=0.5, le=30.0)):
        """Server-Sent Events: pushes the summary and latest node state periodically."""

        async def events():
            while not await request.is_disconnected():
                payload = {"summary": _summary(active_store), "nodes": active_store.list_node_states()}
                yield f"event: snapshot\ndata: {json.dumps(payload, default=str)}\n\n"
                await asyncio.sleep(interval)

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache"})

    return app


def __getattr__(name: str):
    # Lazily create the standalone app so importing this module has no side effects.
    if name == "app":
        global app
        app = create_app()
        return app
    raise AttributeError(name)

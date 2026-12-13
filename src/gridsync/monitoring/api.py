import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from gridsync.storage import SQLiteStore


def create_app(store: SQLiteStore | None = None) -> FastAPI:
    owns_store = store is None
    database_path = os.getenv("GRIDSYNC_DB_PATH", "data/gridsync-monitoring.sqlite3")
    active_store = store or SQLiteStore(Path(database_path))

    app = FastAPI(
        title="GridSync Monitoring API",
        version="0.2.0",
        description="Read-only monitoring endpoints for regional simulation nodes.",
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
            return {"status": "ok", "storage": "available", "service": "gridsync-monitoring"}
        except Exception as exc:
            raise HTTPException(status_code=503, detail="Storage unavailable") from exc

    @app.get("/api/v1/summary")
    async def summary():
        nodes = active_store.list_node_states()
        peers = active_store.list_peer_status()
        transactions = active_store.list_transactions(limit=1000)
        return {
            "node_count": len(nodes),
            "peer_count": len(peers),
            "healthy_peer_count": sum(peer["status"] == "HEALTHY" for peer in peers),
            "suspected_unavailable_peer_count": sum(
                peer["status"] == "SUSPECTED_UNAVAILABLE" for peer in peers
            ),
            "transaction_count": len(transactions),
            "committed_transaction_count": sum(
                item["state"] == "COMMITTED" for item in transactions
            ),
        }

    @app.get("/api/v1/nodes")
    async def list_nodes():
        return {"nodes": active_store.list_node_states()}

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

    if owns_store:
        @app.on_event("shutdown")
        async def close_store():
            active_store.close()

    return app


app = create_app()

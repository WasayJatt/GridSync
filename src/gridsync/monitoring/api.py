from fastapi import FastAPI

app = FastAPI(title="GridSync Monitoring API", version="0.1.0")


@app.get("/health")
async def health():
    return {"status": "ok", "service": "gridsync-monitoring"}


@app.get("/api/v1/nodes")
async def list_nodes():
    return {"nodes": []}

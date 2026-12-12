# GridSync dashboard

Next.js and React monitoring interface for the GridSync simulation. The dashboard is read-only and does not make regional dispatch decisions.

## Requirements

- Node.js 20 or later
- Python environment with GridSync installed
- GridSync Monitoring API running on port 8000

## Run locally

From the repository root:

```powershell
cd dashboard
npm install
$env:NEXT_PUBLIC_GRID_API_URL = "http://127.0.0.1:8000"
npm run dev
```

Open http://localhost:3000.

In a second terminal, from the repository root, run the monitoring API:

```powershell
$env:GRIDSYNC_DB_PATH = "data/gridsync-monitoring.sqlite3"
python -m uvicorn gridsync.monitoring.api:app --reload --port 8000
```

## API integration

The dashboard reads the health, summary, nodes, transactions, peers and events API routes. It refreshes every five seconds. The API reads the local node's SQLite database; each regional node should use its own database file and publish monitoring snapshots through the monitoring integration.

Set NEXT_PUBLIC_GRID_API_URL at build time when the API is hosted at a different address. Set GRIDSYNC_CORS_ORIGINS on the API to the dashboard origin.

## Dashboard scope

Shows regional generation-demand balance, battery energy, node status, peer heartbeat status, transaction state and recent audit events. An empty view means no state has been written to the configured database yet. It does not synthesize or display placeholder node telemetry.

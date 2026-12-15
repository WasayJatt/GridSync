# GridSync dashboard

This is the read-only cluster monitor (Next.js, React Flow, Plotly). It polls every node's monitoring API every 3 s and merges the results. It never issues allocation decisions.

```bash
npm install
npm run dev                # http://localhost:3000
```

The node APIs are configured with `NEXT_PUBLIC_GRID_NODES`. The default is `ISB=http://127.0.0.1:8001,RWP=http://127.0.0.1:8002,LHR=http://127.0.0.1:8003,KHI=http://127.0.0.1:8004`.

Panels:
- KPIs
- region cards showing the §6.1 balance
- network topology, with line loading and flows from the latest validated plan
- power profile
- battery state of charge
- p95 latency per RPC
- merged transactions
- electrical validations
- peer health matrix
- measured parallel speedup
- event stream

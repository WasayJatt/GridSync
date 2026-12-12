"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_GRID_API_URL || "http://127.0.0.1:8000";

type NodeRecord = {
  node_id: string;
  generation_mw?: number;
  demand_mw?: number;
  battery_energy_mwh?: number;
  battery_capacity_mwh?: number;
  power_balance_mw?: number;
  is_deficit?: boolean;
  status?: string;
  updated_at?: string;
};

type TransactionRecord = {
  transaction_id: string;
  state: string;
  version: number;
  payload?: {
    requesting_node?: string;
    requested_power_mw?: number;
    allocations?: { provider_node: string; allocated_power_mw: number }[];
  };
  updated_at?: string;
};

type PeerRecord = {
  peer_id: string;
  status: string;
  last_seen?: number | null;
  payload?: { missed_for_seconds?: number | null };
};

type EventRecord = {
  id: number;
  event_type: string;
  entity_id?: string | null;
  timestamp: string;
  details: Record<string, unknown>;
};

type DashboardData = {
  summary: {
    node_count: number;
    peer_count: number;
    healthy_peer_count: number;
    suspected_unavailable_peer_count: number;
    transaction_count: number;
    committed_transaction_count: number;
  };
  nodes: NodeRecord[];
  transactions: TransactionRecord[];
  peers: PeerRecord[];
  events: EventRecord[];
};

const emptyData: DashboardData = {
  summary: {
    node_count: 0,
    peer_count: 0,
    healthy_peer_count: 0,
    suspected_unavailable_peer_count: 0,
    transaction_count: 0,
    committed_transaction_count: 0,
  },
  nodes: [],
  transactions: [],
  peers: [],
  events: [],
};

async function readJson<T>(path: string): Promise<T> {
  const response = await fetch(API_BASE + path, { cache: "no-store" });
  if (!response.ok) {
    throw new Error("Monitoring API returned HTTP " + response.status);
  }
  return response.json() as Promise<T>;
}

function formatTime(value?: string | null): string {
  if (!value) return "Not recorded";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function MetricCard({ label, value, detail }: { label: string; value: string | number; detail: string }) {
  return (
    <article className="metric-card">
      <p className="muted">{label}</p>
      <strong>{value}</strong>
      <span>{detail}</span>
    </article>
  );
}

function StatusPill({ value }: { value: string }) {
  const normalized = value.toLowerCase().replaceAll("_", "-");
  return <span className={"status-pill status-" + normalized}>{value.replaceAll("_", " ")}</span>;
}

export default function HomePage() {
  const [data, setData] = useState<DashboardData>(emptyData);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [lastUpdated, setLastUpdated] = useState("");

  const refresh = useCallback(async () => {
    try {
      const [summary, nodes, transactions, peers, events] = await Promise.all([
        readJson<DashboardData["summary"]>("/api/v1/summary"),
        readJson<{ nodes: NodeRecord[] }>("/api/v1/nodes"),
        readJson<{ transactions: TransactionRecord[] }>("/api/v1/transactions?limit=30"),
        readJson<{ peers: PeerRecord[] }>("/api/v1/peers"),
        readJson<{ events: EventRecord[] }>("/api/v1/events?limit=12"),
      ]);
      setData({
        summary,
        nodes: nodes.nodes,
        transactions: transactions.transactions,
        peers: peers.peers,
        events: events.events,
      });
      setError("");
      setLastUpdated(new Date().toLocaleTimeString());
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to reach monitoring API");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const interval = window.setInterval(() => void refresh(), 5000);
    return () => window.clearInterval(interval);
  }, [refresh]);

  const maxBalance = useMemo(
    () => Math.max(1, ...data.nodes.map((node) => Math.abs(node.power_balance_mw || 0))),
    [data.nodes],
  );

  return (
    <main className="shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">G</div>
          <div>
            <p className="eyebrow">DISTRIBUTED GRID SIMULATION</p>
            <h1>GridSync</h1>
          </div>
        </div>
        <div className="top-actions">
          <span className="live-indicator"><i /> Auto refresh · 5 seconds</span>
          <button className="refresh-button" onClick={() => void refresh()} disabled={loading}>
            {loading ? "Refreshing..." : "Refresh"}
          </button>
        </div>
      </header>

      <section className="intro">
        <div>
          <p className="eyebrow">OPERATIONS OVERVIEW</p>
          <h2>Regional network monitor</h2>
          <p className="muted">Observe regional balance, peer availability and negotiation history.</p>
        </div>
        <p className="updated">Last updated: {lastUpdated || "Waiting for API"}</p>
      </section>

      {error ? (
        <div className="notice error">
          <strong>Monitoring API unavailable</strong>
          <span>{error}. Start the FastAPI service and verify NEXT_PUBLIC_GRID_API_URL.</span>
        </div>
      ) : null}

      <section className="metrics">
        <MetricCard label="Regional nodes" value={data.summary.node_count} detail="Persisted node snapshots" />
        <MetricCard label="Known peers" value={data.summary.peer_count} detail={data.summary.healthy_peer_count + " healthy"} />
        <MetricCard label="Suspected unavailable" value={data.summary.suspected_unavailable_peer_count} detail="Heartbeat timeout state" />
        <MetricCard label="Committed transactions" value={data.summary.committed_transaction_count} detail={data.summary.transaction_count + " recorded transactions"} />
      </section>

      <section className="panel">
        <div className="section-heading">
          <div>
            <p className="eyebrow">REGIONAL TELEMETRY</p>
            <h3>Generation and demand balance</h3>
          </div>
          <span className="muted">Power in MW · battery in MWh</span>
        </div>
        {data.nodes.length === 0 ? (
          <p className="empty">No regional snapshots have been persisted yet. Node processes will appear here after they publish state.</p>
        ) : (
          <div className="node-grid">
            {data.nodes.map((node) => {
              const balance = node.power_balance_mw || 0;
              const width = Math.max(2, Math.min(100, (Math.abs(balance) / maxBalance) * 100));
              return (
                <article className="node-card" key={node.node_id}>
                  <div className="node-card-head">
                    <strong>{node.node_id}</strong>
                    <StatusPill value={node.status || "UNKNOWN"} />
                  </div>
                  <div className="node-stats">
                    <div><span>Generation</span><b>{(node.generation_mw || 0).toFixed(1)} MW</b></div>
                    <div><span>Demand</span><b>{(node.demand_mw || 0).toFixed(1)} MW</b></div>
                    <div><span>Battery</span><b>{(node.battery_energy_mwh || 0).toFixed(1)} / {(node.battery_capacity_mwh || 0).toFixed(1)} MWh</b></div>
                  </div>
                  <div className="balance-label">
                    <span>Net balance</span>
                    <b className={balance < 0 ? "negative" : "positive"}>{balance >= 0 ? "+" : ""}{balance.toFixed(1)} MW</b>
                  </div>
                  <div className="balance-track">
                    <div className={balance < 0 ? "balance-fill deficit" : "balance-fill surplus"} style={{ width: width + "%" }} />
                  </div>
                  <p className="micro muted">Updated {formatTime(node.updated_at)}</p>
                </article>
              );
            })}
          </div>
        )}
      </section>

      <div className="two-column">
        <section className="panel">
          <div className="section-heading">
            <div><p className="eyebrow">PEER MONITORING</p><h3>Heartbeat status</h3></div>
          </div>
          {data.peers.length === 0 ? <p className="empty">No peer heartbeat records received.</p> : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>Peer</th><th>Status</th><th>Missed for</th></tr></thead>
                <tbody>
                  {data.peers.map((peer) => (
                    <tr key={peer.peer_id}>
                      <td className="strong">{peer.peer_id}</td>
                      <td><StatusPill value={peer.status} /></td>
                      <td>{peer.payload?.missed_for_seconds == null ? "Never" : peer.payload.missed_for_seconds.toFixed(1) + " s"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="micro muted">A heartbeat timeout indicates suspected unavailability, not proof of a process crash.</p>
        </section>

        <section className="panel">
          <div className="section-heading">
            <div><p className="eyebrow">NEGOTIATION STATE</p><h3>Recent transactions</h3></div>
          </div>
          {data.transactions.length === 0 ? <p className="empty">No transactions have been recorded.</p> : (
            <div className="transaction-list">
              {data.transactions.slice(0, 8).map((transaction) => (
                <div className="transaction-row" key={transaction.transaction_id}>
                  <div>
                    <strong>{transaction.transaction_id}</strong>
                    <span className="micro muted">Version {transaction.version} · {transaction.payload?.requesting_node || "Unknown requester"}</span>
                  </div>
                  <StatusPill value={transaction.state} />
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      <section className="panel">
        <div className="section-heading">
          <div><p className="eyebrow">AUDIT LOG</p><h3>Recent system events</h3></div>
        </div>
        {data.events.length === 0 ? <p className="empty">No events recorded.</p> : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Event</th><th>Entity</th><th>Time</th><th>Details</th></tr></thead>
              <tbody>
                {data.events.map((event) => (
                  <tr key={event.id}>
                    <td className="strong">{event.event_type}</td>
                    <td>{event.entity_id || "System"}</td>
                    <td>{formatTime(event.timestamp)}</td>
                    <td className="details-cell">{JSON.stringify(event.details)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <footer>
        <span>GridSync · Academic simulation only</span>
        <span>Monitoring view only · No real grid control</span>
      </footer>
    </main>
  );
}

"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { Plot } from "@/components/Plot";
import { Topology } from "@/components/Topology";
import {
  type BenchmarkRow,
  configuredNodes,
  fetchCluster,
  mergeTransactions,
  type NodeSnapshot,
} from "@/lib/api";

const REFRESH_MS = 3000;
const NODE_COLORS: Record<string, string> = { ISB: "#4cc9f0", RWP: "#ffbd68", LHR: "#c77dff", KHI: "#44cf91" };

const fmt = (value: number | undefined, digits = 1) => (value ?? 0).toFixed(digits);
const pillClass = (status: string) => `status-pill status-${status.toLowerCase().replaceAll("_", "-")}`;

function MetricCard({ label, value, detail }: { label: string; value: string | number; detail: string }) {
  return (
    <article className="metric-card">
      <p className="muted">{label}</p>
      <strong>{value}</strong>
      <span>{detail}</span>
    </article>
  );
}

function Panel({ title, note, children }: { title: string; note?: string; children: React.ReactNode }) {
  return (
    <section className="panel">
      <div className="section-heading">
        <h3>{title}</h3>
        {note ? <span className="muted">{note}</span> : null}
      </div>
      {children}
    </section>
  );
}

export default function Dashboard() {
  const [nodes, setNodes] = useState<NodeSnapshot[]>(() =>
    configuredNodes().map(({ id, url }) => ({
      id, url, online: false, history: [], peers: [], transactions: [], events: [], validations: [], benchmarks: [],
    })),
  );
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  const [selected, setSelected] = useState<string>("ISB");
  const [loading, setLoading] = useState(false);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      setNodes(await fetchCluster());
      setUpdatedAt(new Date());
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = setInterval(() => void refresh(), REFRESH_MS);
    return () => clearInterval(timer);
  }, [refresh]);

  const online = nodes.filter((n) => n.online);
  const transactions = useMemo(() => mergeTransactions(nodes), [nodes]);
  const validations = useMemo(
    () => nodes.flatMap((n) => n.validations).sort((a, b) => b.timestamp.localeCompare(a.timestamp)),
    [nodes],
  );
  const events = useMemo(
    () => nodes.flatMap((n) => n.events).sort((a, b) => b.timestamp.localeCompare(a.timestamp)).slice(0, 25),
    [nodes],
  );
  const network = nodes.find((n) => n.network)?.network;
  const benchmarks: BenchmarkRow[] = nodes.find((n) => n.benchmarks.length)?.benchmarks ?? [];

  const committed = transactions.filter((t) => t.state === "COMMITTED");
  const failedValidations = validations.filter((v) => !v.valid).length;
  const unserved = online.reduce((sum, n) => sum + (n.state?.unserved_mw ?? 0), 0);
  const transferred = committed.reduce(
    (sum, t) => sum + (t.payload.allocations ?? []).reduce((s, a) => s + a.allocated_power_mw, 0), 0);
  const coordination = online
    .map((n) => n.metrics?.latency_ms?.CoordinationTransaction)
    .filter((x): x is NonNullable<typeof x> => Boolean(x && x.count));
  const avgCoordination = coordination.length
    ? coordination.reduce((s, c) => s + c.mean * c.count, 0) / coordination.reduce((s, c) => s + c.count, 0)
    : 0;
  const messages = online.reduce((s, n) => s + (n.metrics?.counters?.messages_sent_total ?? 0), 0);
  const failures = online.reduce((s, n) => s + (n.metrics?.counters?.rpc_failures_total ?? 0), 0);

  const selectedNode = nodes.find((n) => n.id === selected) ?? nodes[0];
  const history = selectedNode?.history ?? [];

  const powerChart = useMemo(() => {
    const x = history.map((h) => h.sim_interval % 24);
    const line = (name: string, y: number[], color: string, dash?: string) => ({
      type: "scatter", mode: "lines", name, x: history.map((h) => h.sim_interval), y,
      line: { color, width: 2, dash }, hovertemplate: "%{y:.1f} MW<extra>" + name + "</extra>",
    });
    void x;
    return [
      line("Demand", history.map((h) => h.demand_mw), "#ff7078"),
      line("Generation", history.map((h) => h.generation_mw), "#4cc9f0"),
      line("Renewable", history.map((h) => h.renewable_mw), "#44cf91", "dot"),
      line("Battery discharge", history.map((h) => h.battery_discharge_mw), "#ffbd68", "dash"),
      line("Imports", history.map((h) => h.imports_mw), "#c77dff"),
      line("Exports", history.map((h) => h.exports_mw), "#8d99ae", "dot"),
    ];
  }, [history]);

  const socChart = useMemo(() => nodes.map((n) => ({
    type: "scatter", mode: "lines", name: n.id,
    x: n.history.map((h) => h.sim_interval), y: n.history.map((h) => h.state_of_charge * 100),
    line: { color: NODE_COLORS[n.id] ?? "#fff", width: 2 },
  })), [nodes]);

  const latencyChart = useMemo(() => {
    const methods = ["RequestEnergy", "SubmitProposal", "NotifyOutcome", "Heartbeat", "ElectricalValidation",
      "ScenarioPlanning", "CoordinationTransaction"];
    return online.map((n) => ({
      type: "bar", name: n.id, x: methods,
      y: methods.map((m) => n.metrics?.latency_ms?.[m]?.p95 ?? 0),
      marker: { color: NODE_COLORS[n.id] ?? "#fff" },
    }));
  }, [online]);

  const benchmarkChart = useMemo(() => {
    const groups = new Map<string, BenchmarkRow[]>();
    for (const row of benchmarks) {
      const key = `${row.workload}${row.mode ? ` (${row.mode.replace("_", " ")})` : ""}`;
      groups.set(key, [...(groups.get(key) ?? []), row]);
    }
    const maxP = Math.max(1, ...benchmarks.map((r) => r.processes));
    return [
      { type: "scatter", mode: "lines", name: "Ideal", x: [1, maxP], y: [1, maxP], line: { color: "#55606e", dash: "dot" } },
      ...[...groups.entries()].map(([name, rows]) => ({
        type: "scatter", mode: "lines+markers", name,
        x: rows.map((r) => r.processes), y: rows.map((r) => r.speedup),
      })),
    ];
  }, [benchmarks]);

  return (
    <main className="shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">⚡</div>
          <div>
            <p className="eyebrow">PARALLEL &amp; DISTRIBUTED COMPUTING</p>
            <h1>GridSync Cluster Monitor</h1>
          </div>
        </div>
        <div className="top-actions">
          <span className="live-indicator"><i /> {online.length}/{nodes.length} node APIs reachable</span>
          <button className="refresh-button" onClick={() => void refresh()} disabled={loading}>
            {loading ? "Refreshing…" : "Refresh"}
          </button>
        </div>
      </header>

      <section className="intro">
        <div>
          <p className="eyebrow">DECENTRALIZED SIMULATION · READ-ONLY MONITOR</p>
          <h2>Regional coordination in real time</h2>
          <p className="muted">
            Each region runs as an independent process. The dashboard combines their monitoring APIs; it never
            makes allocation decisions.
          </p>
        </div>
        <span className="updated">{updatedAt ? `Updated ${updatedAt.toLocaleTimeString()}` : "Connecting…"}</span>
      </section>

      {online.length === 0 ? (
        <div className="notice error">
          <strong>No node API reachable.</strong>
          <span>Start the cluster with: python scripts/run_cluster.py (APIs on ports 8001-8004).</span>
        </div>
      ) : null}

      <section className="metrics">
        <MetricCard label="Committed transactions" value={committed.length}
          detail={`${transactions.length} total · ${fmt(transferred)} MW transferred`} />
        <MetricCard label="Failed electrical validations" value={failedValidations}
          detail="Plans rejected by the pandapower network model" />
        <MetricCard label="Avg coordination time" value={`${fmt(avgCoordination, 0)} ms`}
          detail="Request → offers → confirmations → validation → commit" />
        <MetricCard label="Messages / failures" value={`${fmt(messages, 0)} / ${fmt(failures, 0)}`}
          detail={`Unserved load now: ${fmt(unserved)} MW`} />
      </section>

      <section className="node-grid">
        {nodes.map((n) => {
          const s = n.state;
          const balance = s?.power_balance_mw ?? 0;
          return (
            <article key={n.id} className={`node-card ${selected === n.id ? "selected" : ""}`}
              onClick={() => setSelected(n.id)}>
              <div className="node-card-head">
                <strong>{n.id} <span className="muted">{s?.name ?? ""}</span></strong>
                <span className={pillClass(n.online ? "HEALTHY" : "SUSPECTED_UNAVAILABLE")}>
                  {n.online ? "ONLINE" : "OFFLINE"}
                </span>
              </div>
              {s ? (
                <div className="node-stats">
                  <div><span>Generation (renewable)</span><b>{fmt(s.generation_mw)} ({fmt(s.renewable_mw)}) MW</b></div>
                  <div><span>Demand</span><b>{fmt(s.demand_mw)} MW</b></div>
                  <div><span>Battery</span><b>{fmt(s.battery_energy_mwh)} / {fmt(s.battery_capacity_mwh)} MWh ({fmt(s.state_of_charge * 100, 0)}%)</b></div>
                  <div><span>Charge / discharge</span><b>{fmt(s.battery_charge_mw)} / {fmt(s.battery_discharge_mw)} MW</b></div>
                  <div><span>Imports / exports</span><b>{fmt(s.imports_mw)} / {fmt(s.exports_mw)} MW</b></div>
                  <div><span>Offerable support</span><b>{fmt(s.available_support_mw)} MW</b></div>
                  <div><span>Sim hour · Lamport</span><b>{s.sim_interval % 24}:00 · {s.lamport ?? 0}</b></div>
                </div>
              ) : <p className="empty">{n.error ? `Unreachable (${n.error})` : "Waiting for data…"}</p>}
              <div className="balance-label">
                <span>Balance B = G + P<sub>dis</sub> + imp − D − P<sub>ch</sub> − exp</span>
                <b className={balance < -0.01 ? "negative" : "positive"}>{fmt(balance)} MW</b>
              </div>
            </article>
          );
        })}
      </section>

      <div className="two-column">
        <Panel title="Network topology" note="Line loading and flows from the latest validated plan">
          <Topology nodes={nodes} network={network} validation={validations[0]} />
        </Panel>
        <Panel title={`Power profile · ${selectedNode?.id ?? ""}`} note="Click a region card to switch">
          {history.length ? (
            <Plot data={powerChart} layout={{ xaxis: { title: { text: "Simulation interval (h)" } },
              yaxis: { title: { text: "MW" } } }} height={330} />
          ) : <p className="empty">No history yet.</p>}
        </Panel>
      </div>

      <div className="two-column">
        <Panel title="Battery state of charge" note="All regions, %">
          <Plot data={socChart} layout={{ yaxis: { range: [0, 100], title: { text: "%" } } }} />
        </Panel>
        <Panel title="Communication latency (p95, ms)" note="gRPC calls and node-side processing">
          <Plot data={latencyChart} layout={{ barmode: "group" }} />
        </Panel>
      </div>

      <div className="two-column">
        <Panel title="Coordination transactions" note="Merged across nodes (highest version wins)">
          <div className="table-wrap">
            <table>
              <thead><tr><th>Transaction</th><th>Requester</th><th>Providers</th><th>MW</th><th>State</th><th>v</th></tr></thead>
              <tbody>
                {transactions.slice(0, 12).map((t) => (
                  <tr key={t.transaction_id}>
                    <td className="strong">{t.transaction_id}</td>
                    <td>{t.payload.requesting_node}</td>
                    <td>{(t.payload.allocations ?? []).map((a) => `${a.provider_node} ${fmt(a.allocated_power_mw)}`).join(", ")}</td>
                    <td>{fmt(t.payload.requested_power_mw)}</td>
                    <td><span className={pillClass(t.state)}>{t.state}</span></td>
                    <td>{t.version}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {transactions.length === 0 ? <p className="empty">No transactions yet.</p> : null}
          </div>
        </Panel>
        <Panel title="Electrical validation" note="pandapower: convergence, voltage, line loading">
          <div className="table-wrap">
            <table>
              <thead><tr><th>Transaction</th><th>Result</th><th>Max loading</th><th>Losses</th><th>Reasons</th></tr></thead>
              <tbody>
                {validations.slice(0, 10).map((v) => (
                  <tr key={`${v.source}-${v.transaction_id}`}>
                    <td className="strong">{v.transaction_id}</td>
                    <td><span className={pillClass(v.valid ? "COMMITTED" : "VALIDATION_FAILED")}>{v.valid ? "VALID" : "REJECTED"}</span></td>
                    <td>{fmt(v.max_line_loading_percent)}%</td>
                    <td>{fmt(v.losses_mw, 2)} MW</td>
                    <td className="details-cell">{(v.reasons ?? []).join("; ") || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {validations.length === 0 ? <p className="empty">No validations yet.</p> : null}
          </div>
        </Panel>
      </div>

      <div className="two-column">
        <Panel title="Peer health matrix" note="Heartbeat timeout = suspected, not proven failure">
          <div className="table-wrap">
            <table>
              <thead><tr><th>Observer</th>{nodes.map((n) => <th key={n.id}>{n.id}</th>)}</tr></thead>
              <tbody>
                {nodes.map((observer) => (
                  <tr key={observer.id}>
                    <td className="strong">{observer.id}</td>
                    {nodes.map((target) => {
                      if (target.id === observer.id) return <td key={target.id} className="muted">—</td>;
                      const peer = observer.peers.find((p) => p.peer_id === target.id);
                      const status = observer.online ? peer?.status ?? "UNKNOWN" : "UNKNOWN";
                      return <td key={target.id}><span className={pillClass(status)}>{status.replaceAll("_", " ")}</span></td>;
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
        <Panel title="Parallel speedup" note="S(p) = T_seq / T_p · measured on this hardware">
          {benchmarks.length ? (
            <Plot data={benchmarkChart} layout={{ xaxis: { title: { text: "Processes p" } },
              yaxis: { title: { text: "Speedup" } } }} />
          ) : <p className="empty">Run: python scripts/run_parallel_benchmark.py --store data/ISB.sqlite3</p>}
        </Panel>
      </div>

      <Panel title="Event stream" note="Latest events from every node">
        <div className="table-wrap">
          <table>
            <thead><tr><th>Time</th><th>Node</th><th>Event</th><th>Entity</th><th>Details</th></tr></thead>
            <tbody>
              {events.map((e) => (
                <tr key={`${e.source}-${e.id}`}>
                  <td>{new Date(e.timestamp).toLocaleTimeString()}</td>
                  <td>{e.source}</td>
                  <td className="strong">{e.event_type}</td>
                  <td>{e.entity_id ?? "—"}</td>
                  <td className="details-cell">{JSON.stringify(e.details).slice(0, 220)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      <footer>
        <span>Academic simulation only. It does not control physical infrastructure.</span>
        <span>Negotiation with confirmations is not a formal consensus protocol.</span>
      </footer>
    </main>
  );
}

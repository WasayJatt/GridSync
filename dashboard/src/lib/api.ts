// Read-only client for the per-node monitoring APIs. The dashboard aggregates
// every node's API into one cluster view; it never issues decisions.

export type NodeState = {
  node_id: string;
  name?: string;
  generation_mw: number;
  renewable_mw: number;
  demand_mw: number;
  battery_energy_mwh: number;
  battery_capacity_mwh: number;
  state_of_charge: number;
  battery_charge_mw: number;
  battery_discharge_mw: number;
  imports_mw: number;
  exports_mw: number;
  unserved_mw: number;
  power_balance_mw: number;
  available_support_mw: number;
  sim_interval: number;
  peers?: Record<string, string>;
  lamport?: number;
  updated_at?: string;
};

export type TransactionRecord = {
  transaction_id: string;
  state: string;
  version: number;
  payload: {
    requesting_node?: string;
    requested_power_mw?: number;
    allocations?: { provider_node: string; allocated_power_mw: number }[];
    sim_interval?: number;
  };
  updated_at: string;
};

export type EventRecord = {
  id: number;
  event_type: string;
  entity_id?: string | null;
  timestamp: string;
  details: Record<string, unknown>;
  source?: string;
};

export type ValidationRecord = {
  transaction_id: string;
  valid: boolean;
  converged: boolean;
  reasons: string[];
  max_line_loading_percent: number;
  line_loading_percent: Record<string, number>;
  line_flow_mw: Record<string, number>;
  bus_vm_pu: Record<string, number>;
  losses_mw: number;
  timestamp: string;
  source?: string;
};

export type PeerRecord = { peer_id: string; status: string; last_seen?: number | null };

export type LatencyStats = { count: number; mean: number; p50: number; p95: number; max: number };

export type CommunicationMetrics = {
  counters: Record<string, number>;
  latency_ms: Record<string, LatencyStats>;
  lamport?: number;
  uptime_seconds?: number;
};

export type BenchmarkRow = {
  workload: string;
  mode?: string;
  processes: number;
  speedup: number;
  efficiency: number;
  sequential_median_s: number;
  parallel_median_s: number;
};

export type NetworkInfo = {
  buses: string[];
  slack_bus: string;
  lines: { name: string; from: string; to: string; length_km: number; max_i_ka: number }[];
  limits: { min_vm_pu: number; max_vm_pu: number; max_line_loading_percent: number };
};

export type NodeSnapshot = {
  id: string;
  url: string;
  online: boolean;
  error?: string;
  state?: NodeState;
  history: NodeState[];
  peers: PeerRecord[];
  transactions: TransactionRecord[];
  events: EventRecord[];
  validations: ValidationRecord[];
  metrics?: CommunicationMetrics;
  benchmarks: BenchmarkRow[];
  network?: NetworkInfo;
};

const DEFAULT_NODES =
  "ISB=http://127.0.0.1:8001,RWP=http://127.0.0.1:8002,LHR=http://127.0.0.1:8003,KHI=http://127.0.0.1:8004";

export function configuredNodes(): { id: string; url: string }[] {
  const raw = process.env.NEXT_PUBLIC_GRID_NODES || DEFAULT_NODES;
  return raw
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean)
    .map((item) => {
      const [id, url] = item.split("=");
      return { id: id.trim(), url: (url || "").trim().replace(/\/$/, "") };
    });
}

async function getJson<T>(url: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(url, { cache: "no-store", signal });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return (await response.json()) as T;
}

export async function fetchNode(id: string, url: string): Promise<NodeSnapshot> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 2500);
  const empty: NodeSnapshot = {
    id, url, online: false, history: [], peers: [], transactions: [], events: [], validations: [], benchmarks: [],
  };
  try {
    const s = controller.signal;
    const [nodes, history, peers, transactions, events, validations, metrics, info] = await Promise.all([
      getJson<{ nodes: NodeState[] }>(`${url}/api/v1/nodes`, s),
      getJson<{ history: NodeState[] }>(`${url}/api/v1/history?node_id=${id}&limit=72`, s),
      getJson<{ peers: PeerRecord[] }>(`${url}/api/v1/peers`, s),
      getJson<{ transactions: TransactionRecord[] }>(`${url}/api/v1/transactions?limit=40`, s),
      getJson<{ events: EventRecord[] }>(`${url}/api/v1/events?limit=30`, s),
      getJson<{ validations: ValidationRecord[] }>(`${url}/api/v1/validations?limit=15`, s),
      getJson<{ communication: CommunicationMetrics | null; benchmarks: { rows?: BenchmarkRow[] }[] }>(
        `${url}/api/v1/metrics`, s),
      getJson<{ node: { network?: NetworkInfo } }>(`${url}/api/v1/node`, s),
    ]);
    return {
      ...empty,
      online: true,
      state: nodes.nodes.find((n) => n.node_id === id) ?? nodes.nodes[0],
      history: history.history,
      peers: peers.peers,
      transactions: transactions.transactions,
      events: events.events.map((e) => ({ ...e, source: id })),
      validations: validations.validations.map((v) => ({ ...v, source: id })),
      metrics: metrics.communication ?? undefined,
      benchmarks: metrics.benchmarks[0]?.rows ?? [],
      network: info.node.network,
    };
  } catch (error) {
    return { ...empty, error: error instanceof Error ? error.message : String(error) };
  } finally {
    clearTimeout(timer);
  }
}

export async function fetchCluster(): Promise<NodeSnapshot[]> {
  return Promise.all(configuredNodes().map(({ id, url }) => fetchNode(id, url)));
}

/** Merge transaction copies from every node, keeping the highest version of each. */
export function mergeTransactions(nodes: NodeSnapshot[]): TransactionRecord[] {
  const byId = new Map<string, TransactionRecord>();
  for (const node of nodes) {
    for (const tx of node.transactions) {
      const current = byId.get(tx.transaction_id);
      if (!current || tx.version > current.version) byId.set(tx.transaction_id, tx);
    }
  }
  return [...byId.values()].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
}

"use client";

import { Background, type Edge, type Node, ReactFlow } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useMemo } from "react";

import type { NetworkInfo, NodeSnapshot, ValidationRecord } from "@/lib/api";

const POSITIONS: Record<string, { x: number; y: number }> = {
  ISB: { x: 80, y: 20 },
  RWP: { x: 360, y: 20 },
  LHR: { x: 300, y: 210 },
  KHI: { x: 40, y: 380 },
};

function loadingColor(percent: number): string {
  if (percent >= 90) return "#ff7078";
  if (percent >= 60) return "#ffbd68";
  return "#44cf91";
}

export function Topology({
  nodes, network, validation,
}: { nodes: NodeSnapshot[]; network?: NetworkInfo; validation?: ValidationRecord }) {
  const flowNodes = useMemo<Node[]>(() => {
    const ids = network?.buses ?? nodes.map((n) => n.id);
    return ids.map((id, index) => {
      const snap = nodes.find((n) => n.id === id);
      const state = snap?.state;
      const balance = state ? state.power_balance_mw : 0;
      const online = snap?.online ?? false;
      const border = !online ? "#ff7078" : balance < -0.01 ? "#ff8800" : "#44cf91";
      return {
        id,
        position: POSITIONS[id] ?? { x: 120 * index, y: 120 },
        draggable: false,
        data: {
          label: (
            <div className="flow-node">
              <strong>{id}</strong>
              <span>{state?.name ?? ""}</span>
              {online && state ? (
                <>
                  <span>G {state.generation_mw.toFixed(0)} · D {state.demand_mw.toFixed(0)} MW</span>
                  <span>SoC {(state.state_of_charge * 100).toFixed(0)}%</span>
                  <span className={balance < -0.01 ? "negative" : "positive"}>
                    {state.imports_mw > 0 ? `▼ ${state.imports_mw.toFixed(1)} MW in` : ""}
                    {state.exports_mw > 0 ? `▲ ${state.exports_mw.toFixed(1)} MW out` : ""}
                  </span>
                </>
              ) : (
                <span className="negative">offline</span>
              )}
            </div>
          ),
        },
        style: {
          background: "#151e29",
          color: "#f4f7fb",
          border: `2px solid ${border}`,
          borderRadius: 12,
          width: 170,
          padding: 8,
        },
      };
    });
  }, [nodes, network]);

  const flowEdges = useMemo<Edge[]>(() => {
    return (network?.lines ?? []).map((line) => {
      const loading = validation?.line_loading_percent?.[line.name] ?? 0;
      const flow = validation?.line_flow_mw?.[line.name] ?? 0;
      const color = loadingColor(loading);
      return {
        id: line.name,
        source: line.from,
        target: line.to,
        animated: Math.abs(flow) > 0.5,
        label: `${line.name} · ${loading.toFixed(0)}% · ${Math.abs(flow).toFixed(1)} MW`,
        labelStyle: { fill: "#c1cad5", fontSize: 10 },
        labelBgStyle: { fill: "#101720" },
        style: { stroke: color, strokeWidth: 2 + Math.min(4, loading / 25) },
      };
    });
  }, [network, validation]);

  return (
    <div className="topology">
      <ReactFlow nodes={flowNodes} edges={flowEdges} fitView proOptions={{ hideAttribution: true }}
        nodesConnectable={false} elementsSelectable={false} zoomOnScroll={false} panOnDrag={false}>
        <Background color="#273342" gap={24} />
      </ReactFlow>
    </div>
  );
}

"use client";

import { useEffect, useRef } from "react";

type PlotlyApi = {
  react: (el: HTMLElement, data: unknown[], layout: unknown, config?: unknown) => Promise<unknown>;
  purge: (el: HTMLElement) => void;
};

const BASE_LAYOUT = {
  paper_bgcolor: "rgba(0,0,0,0)",
  plot_bgcolor: "rgba(0,0,0,0)",
  font: { color: "#c1cad5", size: 11 },
  margin: { l: 48, r: 12, t: 10, b: 36 },
  legend: { orientation: "h", y: -0.22 },
  xaxis: { gridcolor: "#273342", zerolinecolor: "#273342" },
  yaxis: { gridcolor: "#273342", zerolinecolor: "#273342" },
};

async function loadPlotly(): Promise<PlotlyApi> {
  const mod = await import("plotly.js-dist-min");
  return (mod.default ?? mod) as PlotlyApi;
}

/** Thin Plotly wrapper; Plotly loads only in the browser. */
export function Plot({ data, layout, height = 260 }: { data: unknown[]; layout?: Record<string, unknown>; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    loadPlotly().then((Plotly) => {
      if (cancelled || !ref.current) return;
      const merged = {
        ...BASE_LAYOUT,
        ...layout,
        xaxis: { ...BASE_LAYOUT.xaxis, ...((layout?.xaxis as object) ?? {}) },
        yaxis: { ...BASE_LAYOUT.yaxis, ...((layout?.yaxis as object) ?? {}) },
      };
      void Plotly.react(ref.current, data, merged, { displayModeBar: false, responsive: true });
    });
    return () => {
      cancelled = true;
    };
  }, [data, layout]);

  useEffect(() => {
    const el = ref.current;
    return () => {
      if (el) void loadPlotly().then((Plotly) => Plotly.purge(el));
    };
  }, []);

  return <div ref={ref} style={{ width: "100%", height }} />;
}

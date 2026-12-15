"""Shared interconnected pandapower network model (proposal sections 5.1 and 6.4).

Each region is one 220 kV bus with a load (demand), a static generator (local
supply dispatched so the region is locally balanced except for scheduled
inter-regional transfers) and interconnecting transmission lines. Reactive power
is balanced locally, so line flows represent the scheduled transfers plus losses,
which the slack bus supplies.
"""

import json
import os
from dataclasses import dataclass
from math import acos, tan
from pathlib import Path

DEFAULT_NETWORK_PATH = Path("config/network.json")


@dataclass(frozen=True, slots=True)
class LineSpec:
    name: str
    from_bus: str
    to_bus: str
    length_km: float
    max_i_ka: float
    r_ohm_per_km: float
    x_ohm_per_km: float
    c_nf_per_km: float


@dataclass(frozen=True, slots=True)
class NetworkSpec:
    base_kv: float
    slack_bus: str
    power_factor: float
    min_vm_pu: float
    max_vm_pu: float
    max_line_loading_percent: float
    lines: tuple[LineSpec, ...]

    @property
    def buses(self) -> list[str]:
        names = {self.slack_bus}
        for line in self.lines:
            names.update((line.from_bus, line.to_bus))
        return sorted(names)

    def to_dict(self) -> dict:
        return {
            "base_kv": self.base_kv,
            "slack_bus": self.slack_bus,
            "buses": self.buses,
            "limits": {
                "min_vm_pu": self.min_vm_pu,
                "max_vm_pu": self.max_vm_pu,
                "max_line_loading_percent": self.max_line_loading_percent,
            },
            "lines": [
                {"name": line.name, "from": line.from_bus, "to": line.to_bus,
                 "length_km": line.length_km, "max_i_ka": line.max_i_ka}
                for line in self.lines
            ],
        }


def load_network_spec(path: str | Path | None = None) -> NetworkSpec:
    spec_path = Path(path or os.getenv("GRIDSYNC_NETWORK_CONFIG") or DEFAULT_NETWORK_PATH)
    data = json.loads(spec_path.read_text(encoding="utf-8"))
    defaults = data.get("line_defaults", {})
    limits = data.get("limits", {})
    lines = tuple(
        LineSpec(
            name=raw.get("name", f"{raw['from']}-{raw['to']}"),
            from_bus=raw["from"],
            to_bus=raw["to"],
            length_km=float(raw["length_km"]),
            max_i_ka=float(raw["max_i_ka"]),
            r_ohm_per_km=float(raw.get("r_ohm_per_km", defaults.get("r_ohm_per_km", 0.06))),
            x_ohm_per_km=float(raw.get("x_ohm_per_km", defaults.get("x_ohm_per_km", 0.4))),
            c_nf_per_km=float(raw.get("c_nf_per_km", defaults.get("c_nf_per_km", 0.0))),
        )
        for raw in data["lines"]
    )
    return NetworkSpec(
        base_kv=float(data.get("base_kv", 220.0)),
        slack_bus=data["slack_bus"],
        power_factor=float(data.get("power_factor", 0.95)),
        min_vm_pu=float(limits.get("min_vm_pu", 0.95)),
        max_vm_pu=float(limits.get("max_vm_pu", 1.05)),
        max_line_loading_percent=float(limits.get("max_line_loading_percent", 100.0)),
        lines=lines,
    )


def build_net(spec: NetworkSpec, demand_mw: dict[str, float], net_export_mw: dict[str, float],
              excluded_lines: frozenset[str] = frozenset()):
    """Create the pandapower network for one operating plan.

    net_export_mw[region] > 0 means the region exports (scheduled transfers out).
    excluded_lines removes lines for N-1 contingency studies.
    """
    import pandapower as pp

    net = pp.create_empty_network(name="GridSync shared network")
    q_ratio = tan(acos(spec.power_factor))
    bus_index = {}
    for name in spec.buses:
        bus_index[name] = pp.create_bus(net, vn_kv=spec.base_kv, name=name)
    for line in spec.lines:
        if line.name in excluded_lines:
            continue
        pp.create_line_from_parameters(
            net,
            from_bus=bus_index[line.from_bus],
            to_bus=bus_index[line.to_bus],
            length_km=line.length_km,
            r_ohm_per_km=line.r_ohm_per_km,
            x_ohm_per_km=line.x_ohm_per_km,
            c_nf_per_km=line.c_nf_per_km,
            max_i_ka=line.max_i_ka,
            name=line.name,
        )
    pp.create_ext_grid(net, bus=bus_index[spec.slack_bus], vm_pu=1.0, name="slack")
    for name in spec.buses:
        demand = max(0.0, float(demand_mw.get(name, 0.0)))
        export = float(net_export_mw.get(name, 0.0))
        q = demand * q_ratio
        pp.create_load(net, bus=bus_index[name], p_mw=demand, q_mvar=q, name=f"{name}-load")
        pp.create_sgen(net, bus=bus_index[name], p_mw=demand + export, q_mvar=q, name=f"{name}-supply")
    return net

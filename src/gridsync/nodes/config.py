"""Typed loader for config/regions.json with environment overrides."""

import json
import os
from dataclasses import dataclass, field, replace
from pathlib import Path

DEFAULT_CONFIG_PATH = Path("config/regions.json")


@dataclass(frozen=True, slots=True)
class BatteryConfig:
    capacity_mwh: float
    stored_energy_mwh: float
    max_charge_mw: float
    max_discharge_mw: float
    charge_efficiency: float = 0.95
    discharge_efficiency: float = 0.95
    reserve_mwh: float = 0.0


@dataclass(frozen=True, slots=True)
class RenewableConfig:
    solar_mw: float = 0.0
    wind_mw: float = 0.0


@dataclass(frozen=True, slots=True)
class SimulationConfig:
    time_step_hours: float = 1.0
    tick_seconds: float = 5.0
    start_hour: int = 0
    seed: int = 7
    heartbeat_interval_seconds: float = 1.0
    heartbeat_timeout_seconds: float = 4.0
    rpc_timeout_seconds: float = 2.0
    transaction_deadline_seconds: float = 8.0
    min_request_mw: float = 0.5


@dataclass(frozen=True, slots=True)
class RegionConfig:
    node_id: str
    name: str
    host: str
    grpc_port: int
    api_port: int
    generation_mw: float
    demand_mw: float
    battery: BatteryConfig
    renewable: RenewableConfig = field(default_factory=RenewableConfig)
    reserve_margin_mw: float = 0.0
    peers: tuple[str, ...] = ()

    @property
    def grpc_address(self) -> str:
        return f"{self.host}:{self.grpc_port}"


@dataclass(frozen=True, slots=True)
class ClusterConfig:
    simulation: SimulationConfig
    regions: dict[str, RegionConfig]

    def region(self, node_id: str) -> RegionConfig:
        try:
            return self.regions[node_id]
        except KeyError as exc:
            raise KeyError(f"Unknown node_id {node_id!r}; known: {sorted(self.regions)}") from exc

    def peers_of(self, node_id: str, active: set[str] | None = None) -> list[RegionConfig]:
        """Static peer list, optionally restricted to the nodes running in this experiment."""
        region = self.region(node_id)
        return [
            self.regions[peer]
            for peer in region.peers
            if peer in self.regions and (active is None or peer in active)
        ]


def _region(raw: dict) -> RegionConfig:
    return RegionConfig(
        node_id=raw["node_id"],
        name=raw.get("name", raw["node_id"]),
        host=raw.get("host", "127.0.0.1"),
        grpc_port=int(raw["grpc_port"]),
        api_port=int(raw.get("api_port", 8000)),
        generation_mw=float(raw["generation_mw"]),
        demand_mw=float(raw["demand_mw"]),
        battery=BatteryConfig(**raw["battery"]),
        renewable=RenewableConfig(**raw.get("renewable", {})),
        reserve_margin_mw=float(raw.get("reserve_margin_mw", 0.0)),
        peers=tuple(raw.get("peers", ())),
    )


def load_cluster_config(path: str | Path | None = None) -> ClusterConfig:
    config_path = Path(path or os.getenv("GRIDSYNC_CONFIG") or DEFAULT_CONFIG_PATH)
    data = json.loads(config_path.read_text(encoding="utf-8"))
    simulation_raw = dict(data.get("simulation", {}))
    known = SimulationConfig.__dataclass_fields__
    simulation = SimulationConfig(**{k: v for k, v in simulation_raw.items() if k in known})
    tick = os.getenv("GRIDSYNC_TICK_SECONDS")
    if tick:
        simulation = replace(simulation, tick_seconds=float(tick))
    regions = {}
    for raw in data["regions"]:
        region = _region(raw)
        # Deployment override, e.g. GRIDSYNC_HOST_ISB=isb (Docker) or a LAN IP address.
        host = os.getenv(f"GRIDSYNC_HOST_{region.node_id}")
        if host:
            region = replace(region, host=host)
        if region.node_id in regions:
            raise ValueError(f"Duplicate node_id in config: {region.node_id}")
        regions[region.node_id] = region
    return ClusterConfig(simulation=simulation, regions=regions)

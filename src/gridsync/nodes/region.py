from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from math import isfinite


@dataclass(slots=True)
class RegionalState:
    """Snapshot of one region for persistence, heartbeats and monitoring.

    generation_mw is total generation (conventional plus renewable). The balance
    follows proposal section 6.1, extended with contracted imports and exports:
    B = G + P_dis + imports - D - P_ch - exports.
    """

    node_id: str
    generation_mw: float
    demand_mw: float
    battery_energy_mwh: float
    available_support_mw: float = 0.0
    battery_capacity_mwh: float = 0.0
    status: str = "HEALTHY"
    renewable_mw: float = 0.0
    battery_charge_mw: float = 0.0
    battery_discharge_mw: float = 0.0
    imports_mw: float = 0.0
    exports_mw: float = 0.0
    unserved_mw: float = 0.0
    curtailed_mw: float = 0.0
    sim_interval: int = 0

    def __post_init__(self) -> None:
        if not self.node_id:
            raise ValueError("node_id is required")
        values = (
            self.generation_mw,
            self.demand_mw,
            self.battery_energy_mwh,
            self.available_support_mw,
            self.battery_capacity_mwh,
            self.renewable_mw,
            self.battery_charge_mw,
            self.battery_discharge_mw,
            self.imports_mw,
            self.exports_mw,
            self.unserved_mw,
            self.curtailed_mw,
        )
        if any(not isfinite(value) or value < 0 for value in values):
            raise ValueError("Regional power and energy values must be finite and non-negative")
        if self.battery_capacity_mwh and self.battery_energy_mwh > self.battery_capacity_mwh + 1e-9:
            raise ValueError("battery_energy_mwh cannot exceed battery_capacity_mwh")

    @property
    def power_balance_mw(self) -> float:
        return (
            self.generation_mw
            + self.battery_discharge_mw
            + self.imports_mw
            - self.demand_mw
            - self.battery_charge_mw
            - self.exports_mw
        )

    @property
    def is_deficit(self) -> bool:
        return self.power_balance_mw < -1e-9

    @property
    def state_of_charge(self) -> float:
        if not self.battery_capacity_mwh:
            return 0.0
        return self.battery_energy_mwh / self.battery_capacity_mwh

    def to_record(self) -> dict:
        record = asdict(self)
        record["updated_at"] = datetime.now(UTC).isoformat()
        record["power_balance_mw"] = self.power_balance_mw
        record["is_deficit"] = self.is_deficit
        record["state_of_charge"] = self.state_of_charge
        return record

    def persist(self, store) -> None:
        store.save_node_state(self.node_id, self.to_record())

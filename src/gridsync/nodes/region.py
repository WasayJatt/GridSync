from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from math import isfinite


@dataclass(slots=True)
class RegionalState:
    node_id: str
    generation_mw: float
    demand_mw: float
    battery_energy_mwh: float
    available_support_mw: float = 0.0
    battery_capacity_mwh: float = 0.0
    status: str = "HEALTHY"

    def __post_init__(self) -> None:
        if not self.node_id:
            raise ValueError("node_id is required")
        values = (
            self.generation_mw,
            self.demand_mw,
            self.battery_energy_mwh,
            self.available_support_mw,
            self.battery_capacity_mwh,
        )
        if any(not isfinite(value) or value < 0 for value in values):
            raise ValueError("Regional power and energy values must be finite and non-negative")
        if self.battery_capacity_mwh and self.battery_energy_mwh > self.battery_capacity_mwh:
            raise ValueError("battery_energy_mwh cannot exceed battery_capacity_mwh")

    @property
    def power_balance_mw(self) -> float:
        return self.generation_mw - self.demand_mw

    @property
    def is_deficit(self) -> bool:
        return self.power_balance_mw < 0

    def to_record(self) -> dict:
        record = asdict(self)
        record["updated_at"] = datetime.now(timezone.utc).isoformat()
        record["power_balance_mw"] = self.power_balance_mw
        record["is_deficit"] = self.is_deficit
        return record

    def persist(self, store) -> None:
        store.save_node_state(self.node_id, self.to_record())

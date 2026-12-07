from dataclasses import dataclass


@dataclass(slots=True)
class RegionalState:
    node_id: str
    generation_mw: float
    demand_mw: float
    battery_energy_mwh: float
    available_support_mw: float = 0.0

    @property
    def power_balance_mw(self) -> float:
        return self.generation_mw - self.demand_mw

    @property
    def is_deficit(self) -> bool:
        return self.power_balance_mw < 0

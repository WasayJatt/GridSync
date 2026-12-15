"""Battery energy model from proposal section 6.2.

E(t+1) = E(t) + eta_c * P_ch * dt - P_dis * dt / eta_d
"""

from dataclasses import dataclass
from math import isfinite

from .config import BatteryConfig

_EPS = 1e-9


@dataclass(slots=True)
class Battery:
    capacity_mwh: float
    energy_mwh: float
    max_charge_mw: float
    max_discharge_mw: float
    charge_efficiency: float = 0.95
    discharge_efficiency: float = 0.95
    reserve_mwh: float = 0.0

    def __post_init__(self) -> None:
        values = (
            self.capacity_mwh, self.energy_mwh, self.max_charge_mw,
            self.max_discharge_mw, self.reserve_mwh,
        )
        if any(not isfinite(v) or v < 0 for v in values):
            raise ValueError("Battery values must be finite and non-negative")
        if not 0 < self.charge_efficiency <= 1 or not 0 < self.discharge_efficiency <= 1:
            raise ValueError("Efficiencies must be in (0, 1]")
        if self.energy_mwh > self.capacity_mwh + _EPS:
            raise ValueError("Stored energy cannot exceed capacity")
        if self.reserve_mwh > self.capacity_mwh:
            raise ValueError("Reserve cannot exceed capacity")

    @classmethod
    def from_config(cls, config: BatteryConfig) -> "Battery":
        return cls(
            capacity_mwh=config.capacity_mwh,
            energy_mwh=config.stored_energy_mwh,
            max_charge_mw=config.max_charge_mw,
            max_discharge_mw=config.max_discharge_mw,
            charge_efficiency=config.charge_efficiency,
            discharge_efficiency=config.discharge_efficiency,
            reserve_mwh=config.reserve_mwh,
        )

    @property
    def state_of_charge(self) -> float:
        return self.energy_mwh / self.capacity_mwh if self.capacity_mwh else 0.0

    def max_discharge_power_mw(self, dt_hours: float) -> float:
        """Largest discharge power sustainable for dt without breaching the energy reserve."""
        _check_dt(dt_hours)
        usable = max(0.0, self.energy_mwh - self.reserve_mwh)
        return min(self.max_discharge_mw, usable * self.discharge_efficiency / dt_hours)

    def max_charge_power_mw(self, dt_hours: float) -> float:
        _check_dt(dt_hours)
        headroom = max(0.0, self.capacity_mwh - self.energy_mwh)
        return min(self.max_charge_mw, headroom / (self.charge_efficiency * dt_hours))

    def next_energy(self, charge_mw: float, discharge_mw: float, dt_hours: float) -> float:
        """Energy after one interval (section 6.2), validating every operating limit."""
        _check_dt(dt_hours)
        if charge_mw < 0 or discharge_mw < 0:
            raise ValueError("Charge and discharge power must be non-negative")
        if charge_mw > _EPS and discharge_mw > _EPS:
            raise ValueError("A battery cannot charge and discharge in the same interval")
        if charge_mw > self.max_charge_power_mw(dt_hours) + _EPS:
            raise ValueError("Charge power exceeds the battery limit")
        if discharge_mw > self.max_discharge_power_mw(dt_hours) + _EPS:
            raise ValueError("Discharge power exceeds the battery limit or energy reserve")
        energy = (
            self.energy_mwh
            + self.charge_efficiency * charge_mw * dt_hours
            - discharge_mw * dt_hours / self.discharge_efficiency
        )
        return min(self.capacity_mwh, max(0.0, energy))

    def step(self, charge_mw: float, discharge_mw: float, dt_hours: float) -> float:
        self.energy_mwh = self.next_energy(charge_mw, discharge_mw, dt_hours)
        return self.energy_mwh


def _check_dt(dt_hours: float) -> None:
    if not isfinite(dt_hours) or dt_hours <= 0:
        raise ValueError("dt_hours must be finite and positive")

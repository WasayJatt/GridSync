"""Regional resource manager: generation, demand, battery dispatch, contracts and holds.

Coordination plans support for the *next* simulation interval. A provider places a
capacity hold when it accepts a proposal so the same capacity cannot be promised
to two concurrent requests. A committed transaction becomes a contract (import on
the requester, export on each provider) applied when that interval is dispatched.
"""

from dataclasses import dataclass
from threading import RLock
from time import monotonic

from . import profiles
from .battery import Battery
from .config import RegionConfig
from .region import RegionalState

_EPS = 1e-9


@dataclass(frozen=True, slots=True)
class Contract:
    transaction_id: str
    counterparty: str
    power_mw: float
    interval: int
    direction: str  # "import" or "export"


@dataclass(frozen=True, slots=True)
class Hold:
    transaction_id: str
    power_mw: float
    interval: int
    expires_at_monotonic: float


@dataclass(frozen=True, slots=True)
class OfferDecision:
    can_support: bool
    available_power_mw: float
    reserve_power_mw: float
    reason: str


class RegionalGrid:
    def __init__(
        self,
        config: RegionConfig,
        start_interval: int = 0,
        dt_hours: float = 1.0,
        seed: int = 7,
        demand_scale: float = 1.0,
    ) -> None:
        self.config = config
        self.dt_hours = dt_hours
        self.seed = seed
        self.demand_scale = demand_scale
        self.battery = Battery.from_config(config.battery)
        self.interval = start_interval
        self._lock = RLock()
        self._contracts: dict[tuple[str, str], Contract] = {}
        self._holds: dict[str, Hold] = {}
        self._state = self._dispatch_preview(start_interval)

    # ----- forecasts ---------------------------------------------------------
    def conventional_mw(self, interval: int) -> float:
        return self.config.generation_mw

    def renewable_mw(self, interval: int) -> float:
        r = self.config.renewable
        return profiles.renewable_mw(interval, r.solar_mw, r.wind_mw, self.seed, self.config.node_id)

    def demand_mw(self, interval: int) -> float:
        return profiles.demand_mw(interval, self.config.demand_mw) * self.demand_scale

    def contracted_mw(self, interval: int, direction: str) -> float:
        with self._lock:
            return sum(
                c.power_mw for c in self._contracts.values()
                if c.interval == interval and c.direction == direction
            )

    def held_mw(self, interval: int) -> float:
        now = monotonic()
        with self._lock:
            return sum(
                h.power_mw for h in self._holds.values()
                if h.interval == interval and h.expires_at_monotonic > now
            )

    def net_position_mw(self, interval: int) -> float:
        """Supply minus demand before battery dispatch, including contracts and holds."""
        return (
            self.conventional_mw(interval)
            + self.renewable_mw(interval)
            + self.contracted_mw(interval, "import")
            - self.demand_mw(interval)
            - self.contracted_mw(interval, "export")
            - self.held_mw(interval)
        )

    def support_needed_mw(self, interval: int) -> float:
        """Deficit (step 1 shortage detection) left after the local battery does what it can."""
        net = self.net_position_mw(interval)
        if net >= 0:
            return 0.0
        return max(0.0, -net - self.battery.max_discharge_power_mw(self.dt_hours))

    def spare_capacity_mw(self, interval: int) -> float:
        """Surplus generation plus battery discharge headroom, after own needs and holds."""
        net = self.net_position_mw(interval)
        return max(0.0, net + self.battery.max_discharge_power_mw(self.dt_hours))

    # ----- provider decisions (steps 3, 4, 6, 9) ----------------------------
    def evaluate_offer(self, interval: int) -> OfferDecision:
        spare = self.spare_capacity_mw(interval)
        reserve = self.config.reserve_margin_mw
        if spare <= reserve + _EPS:
            return OfferDecision(False, 0.0, 0.0, "No capacity above the operating reserve")
        return OfferDecision(True, spare, reserve, "Surplus available")

    def place_hold(self, transaction_id: str, power_mw: float, interval: int, ttl_seconds: float) -> tuple[bool, str]:
        if power_mw <= 0:
            return False, "Hold power must be positive"
        with self._lock:
            existing = self._holds.get(transaction_id)
            if existing is not None:
                if abs(existing.power_mw - power_mw) < 1e-6 and existing.interval == interval:
                    return True, "Hold already placed"
                self._holds.pop(transaction_id)
            deliverable = self.spare_capacity_mw(interval) - self.config.reserve_margin_mw
            if power_mw > deliverable + 1e-6:
                if existing is not None:
                    self._holds[transaction_id] = existing
                return False, f"Only {max(0.0, deliverable):.2f} MW deliverable for interval {interval}"
            self._holds[transaction_id] = Hold(transaction_id, power_mw, interval, monotonic() + ttl_seconds)
        return True, "Capacity held"

    def release_hold(self, transaction_id: str) -> bool:
        with self._lock:
            return self._holds.pop(transaction_id, None) is not None

    def has_hold(self, transaction_id: str) -> bool:
        with self._lock:
            return transaction_id in self._holds

    def add_contract(self, contract: Contract) -> bool:
        """Idempotently record a committed import or export."""
        if contract.direction not in {"import", "export"}:
            raise ValueError("direction must be import or export")
        key = (contract.transaction_id, contract.counterparty)
        with self._lock:
            if key in self._contracts:
                return False
            if contract.direction == "export":
                self._holds.pop(contract.transaction_id, None)
            self._contracts[key] = contract
        return True

    def contracts(self) -> list[Contract]:
        with self._lock:
            return sorted(self._contracts.values(), key=lambda c: (c.interval, c.transaction_id))

    def expire_holds(self) -> list[str]:
        now = monotonic()
        with self._lock:
            expired = [tid for tid, h in self._holds.items() if h.expires_at_monotonic <= now]
            for tid in expired:
                self._holds.pop(tid)
        return expired

    # ----- dispatch ----------------------------------------------------------
    def _dispatch_preview(self, interval: int) -> RegionalState:
        generation = self.conventional_mw(interval)
        renewable = self.renewable_mw(interval)
        demand = self.demand_mw(interval)
        imports = self.contracted_mw(interval, "import")
        exports = self.contracted_mw(interval, "export")
        net = generation + renewable + imports - demand - exports
        discharge = charge = unserved = curtailed = 0.0
        if net < 0:
            discharge = min(-net, self.battery.max_discharge_power_mw(self.dt_hours))
            unserved = -net - discharge
        else:
            charge = min(net, self.battery.max_charge_power_mw(self.dt_hours))
            curtailed = net - charge
        return RegionalState(
            node_id=self.config.node_id,
            generation_mw=generation + renewable,
            demand_mw=demand,
            battery_energy_mwh=self.battery.energy_mwh,
            available_support_mw=0.0,
            battery_capacity_mwh=self.battery.capacity_mwh,
            renewable_mw=renewable,
            battery_charge_mw=charge,
            battery_discharge_mw=discharge,
            imports_mw=imports,
            exports_mw=exports,
            unserved_mw=max(0.0, unserved),
            curtailed_mw=max(0.0, curtailed),
            sim_interval=interval,
        )

    def advance(self) -> RegionalState:
        """Move to the next interval, dispatch the battery and drop stale contracts."""
        with self._lock:
            self.interval += 1
            state = self._dispatch_preview(self.interval)
            self.battery.step(state.battery_charge_mw, state.battery_discharge_mw, self.dt_hours)
            state.battery_energy_mwh = self.battery.energy_mwh
            self._contracts = {
                k: c for k, c in self._contracts.items() if c.interval >= self.interval
            }
            self._holds = {k: h for k, h in self._holds.items() if h.interval > self.interval}
            state.available_support_mw = self.evaluate_offer(self.interval + 1).available_power_mw
            self._state = state
            return state

    def snapshot(self) -> RegionalState:
        with self._lock:
            return self._state

    def restore(self, record: dict) -> None:
        """Resume from a persisted RegionalState record after a restart."""
        with self._lock:
            energy = float(record.get("battery_energy_mwh", self.battery.energy_mwh))
            self.battery.energy_mwh = min(self.battery.capacity_mwh, max(0.0, energy))
            self.interval = int(record.get("sim_interval", self.interval))
            self._state = self._dispatch_preview(self.interval)
            self._state.battery_energy_mwh = self.battery.energy_mwh

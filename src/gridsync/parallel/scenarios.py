from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Scenario:
    scenario_id: str
    generation_mw: float
    demand_mw: float
    battery_discharge_mw: float = 0.0
    battery_charge_mw: float = 0.0
    external_support_mw: float = 0.0


@dataclass(frozen=True, slots=True)
class ScenarioResult:
    scenario_id: str
    balance_mw: float
    feasible_basic_balance: bool


def evaluate_scenario(scenario: Scenario) -> ScenarioResult:
    values = (
        scenario.generation_mw, scenario.demand_mw,
        scenario.battery_discharge_mw, scenario.battery_charge_mw,
        scenario.external_support_mw,
    )
    if any(value < 0 for value in values):
        raise ValueError("Scenario power values cannot be negative")
    balance = (
        scenario.generation_mw + scenario.battery_discharge_mw
        + scenario.external_support_mw - scenario.demand_mw
        - scenario.battery_charge_mw
    )
    return ScenarioResult(scenario.scenario_id, balance, balance >= 0)

from dataclasses import dataclass
from math import cos, isfinite, pi, sin


@dataclass(frozen=True, slots=True)
class Scenario:
    scenario_id: str
    generation_mw: float
    demand_mw: float
    battery_discharge_mw: float = 0.0
    battery_charge_mw: float = 0.0
    external_support_mw: float = 0.0
    generation_variation_mw: float = 0.0
    demand_variation_mw: float = 0.0
    samples: int = 2048


@dataclass(frozen=True, slots=True)
class ScenarioResult:
    scenario_id: str
    balance_mw: float
    feasible_basic_balance: bool
    minimum_balance_mw: float
    mean_balance_mw: float
    loss_of_load_probability: float


def evaluate_scenario(scenario: Scenario) -> ScenarioResult:
    values = (
        scenario.generation_mw,
        scenario.demand_mw,
        scenario.battery_discharge_mw,
        scenario.battery_charge_mw,
        scenario.external_support_mw,
        scenario.generation_variation_mw,
        scenario.demand_variation_mw,
    )
    if not scenario.scenario_id:
        raise ValueError("scenario_id is required")
    if any(not isfinite(value) or value < 0 for value in values):
        raise ValueError("Scenario power values must be finite and non-negative")
    if scenario.samples < 1:
        raise ValueError("samples must be at least one")
    if scenario.generation_variation_mw > scenario.generation_mw:
        raise ValueError("generation_variation_mw cannot exceed base generation")
    if scenario.demand_variation_mw > scenario.demand_mw:
        raise ValueError("demand_variation_mw cannot exceed base demand")

    fixed_supply = (
        scenario.generation_mw
        + scenario.battery_discharge_mw
        + scenario.external_support_mw
        - scenario.battery_charge_mw
    )
    baseline_balance = fixed_supply - scenario.demand_mw
    minimum_balance = float("inf")
    total_balance = 0.0
    loss_samples = 0

    # Deterministic sensitivity sweep for renewable output and demand variation.
    for index in range(scenario.samples):
        angle = (2.0 * pi * index) / scenario.samples
        generation = scenario.generation_mw + scenario.generation_variation_mw * sin(angle)
        demand = scenario.demand_mw + scenario.demand_variation_mw * cos(angle)
        balance = (
            generation
            + scenario.battery_discharge_mw
            + scenario.external_support_mw
            - demand
            - scenario.battery_charge_mw
        )
        minimum_balance = min(minimum_balance, balance)
        total_balance += balance
        if balance < 0:
            loss_samples += 1

    return ScenarioResult(
        scenario_id=scenario.scenario_id,
        balance_mw=baseline_balance,
        feasible_basic_balance=baseline_balance >= 0,
        minimum_balance_mw=minimum_balance,
        mean_balance_mw=total_balance / scenario.samples,
        loss_of_load_probability=loss_samples / scenario.samples,
    )

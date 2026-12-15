"""Support planning with parallel scenario evaluation (proposal section 6.5).

Before requesting support, a node evaluates candidate external-support levels
under renewable and demand uncertainty and requests the smallest level whose
loss-of-load probability stays under a threshold. Each candidate is an
independent Scenario evaluated by the existing evaluate_scenario function, so the
work parallelises across a process pool.
"""

from dataclasses import dataclass

from .scenarios import Scenario, ScenarioResult


@dataclass(frozen=True, slots=True)
class PlanningInputs:
    node_id: str
    interval: int
    conventional_mw: float
    renewable_mw: float
    demand_mw: float
    contracted_import_mw: float
    contracted_export_mw: float
    battery_discharge_mw: float
    deterministic_need_mw: float
    renewable_uncertainty: float = 0.30
    demand_uncertainty: float = 0.03
    max_margin_mw: float = 10.0
    candidates: int = 12
    samples: int = 4096
    lolp_threshold: float = 0.05


@dataclass(frozen=True, slots=True)
class PlanningDecision:
    requested_mw: float
    lolp: float
    candidates_evaluated: int
    results: tuple[ScenarioResult, ...]


def build_candidates(inputs: PlanningInputs) -> list[Scenario]:
    generation = inputs.conventional_mw + inputs.renewable_mw + inputs.contracted_import_mw
    demand = inputs.demand_mw + inputs.contracted_export_mw
    steps = max(1, inputs.candidates - 1)
    scenarios = []
    for index in range(inputs.candidates):
        support = inputs.deterministic_need_mw + inputs.max_margin_mw * index / steps
        scenarios.append(Scenario(
            scenario_id=f"{inputs.node_id}-{inputs.interval}-S{index:02d}",
            generation_mw=generation,
            demand_mw=demand,
            battery_discharge_mw=inputs.battery_discharge_mw,
            external_support_mw=support,
            generation_variation_mw=min(generation, inputs.renewable_mw * inputs.renewable_uncertainty),
            demand_variation_mw=min(demand, demand * inputs.demand_uncertainty),
            samples=inputs.samples,
        ))
    return scenarios


def choose_support(inputs: PlanningInputs, scenarios: list[Scenario],
                   results: list[ScenarioResult]) -> PlanningDecision:
    for scenario, result in zip(scenarios, results, strict=False):
        if result.loss_of_load_probability <= inputs.lolp_threshold:
            return PlanningDecision(scenario.external_support_mw, result.loss_of_load_probability,
                                    len(results), tuple(results))
    last = scenarios[-1]
    return PlanningDecision(last.external_support_mw, results[-1].loss_of_load_probability,
                            len(results), tuple(results))

from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor
from .scenarios import Scenario, ScenarioResult, evaluate_scenario


def evaluate_sequential(scenarios: Iterable[Scenario]) -> list[ScenarioResult]:
    return [evaluate_scenario(item) for item in scenarios]


def evaluate_parallel(
    scenarios: Iterable[Scenario], max_workers: int | None = None
) -> list[ScenarioResult]:
    """Use from a script protected by if __name__ == '__main__' on Windows."""
    items = list(scenarios)
    if not items:
        return []
    with ProcessPoolExecutor(max_workers=max_workers) as pool:
        return list(pool.map(evaluate_scenario, items))

from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor

from .scenarios import Scenario, ScenarioResult, evaluate_scenario


def evaluate_sequential(scenarios: Iterable[Scenario]) -> list[ScenarioResult]:
    return [evaluate_scenario(item) for item in scenarios]


def evaluate_parallel(
    scenarios: Iterable[Scenario],
    max_workers: int | None = None,
    chunksize: int = 1,
) -> list[ScenarioResult]:
    """Evaluate independent scenarios in processes.

    Call from a script protected by the standard main-module guard on Windows.
    """
    items = list(scenarios)
    if not items:
        return []
    if max_workers is not None and max_workers <= 0:
        raise ValueError("max_workers must be positive")
    if chunksize <= 0:
        raise ValueError("chunksize must be positive")
    with ProcessPoolExecutor(max_workers=max_workers) as pool:
        return list(pool.map(evaluate_scenario, items, chunksize=chunksize))

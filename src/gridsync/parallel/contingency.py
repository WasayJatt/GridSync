"""N-1 contingency analysis: one independent power flow per (plan, line outage).

A realistic CPU-bound workload for sequential-versus-parallel experiments.
"""

from concurrent.futures import ProcessPoolExecutor

from gridsync.electrical import NetworkSpec, PlanInput, ValidationResult, contingency_cases, validate_contingency


def contingency_tasks(spec: NetworkSpec, plans: list[PlanInput]) -> list[tuple]:
    return [(spec, plan, case) for plan in plans for case in contingency_cases(spec)]


def run_contingencies_sequential(tasks: list[tuple]) -> list[ValidationResult]:
    return [validate_contingency(task) for task in tasks]


def run_contingencies_parallel(tasks: list[tuple], max_workers: int | None = None,
                               chunksize: int = 1) -> list[ValidationResult]:
    if not tasks:
        return []
    with ProcessPoolExecutor(max_workers=max_workers) as pool:
        return list(pool.map(validate_contingency, tasks, chunksize=chunksize))


def summarise(results: list[ValidationResult]) -> dict:
    secure = sum(r.valid for r in results)
    return {
        "cases": len(results),
        "secure_cases": secure,
        "insecure_cases": len(results) - secure,
        "max_line_loading_percent": max((r.max_line_loading_percent for r in results), default=0.0),
    }

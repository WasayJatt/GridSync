from dataclasses import dataclass
from math import isfinite
from statistics import mean, median, stdev
from time import perf_counter


@dataclass(frozen=True, slots=True)
class RepeatedBenchmark:
    runs_seconds: tuple[float, ...]
    mean_seconds: float
    median_seconds: float
    standard_deviation_seconds: float


def benchmark(function, scenarios, **kwargs):
    items = list(scenarios)
    start = perf_counter()
    results = function(items, **kwargs)
    return results, perf_counter() - start


def benchmark_repeated(function, scenarios, repeats: int = 3, **kwargs) -> RepeatedBenchmark:
    if repeats < 1:
        raise ValueError("repeats must be at least one")
    items = list(scenarios)
    durations = []
    for _ in range(repeats):
        started = perf_counter()
        function(items, **kwargs)
        durations.append(perf_counter() - started)
    return RepeatedBenchmark(
        runs_seconds=tuple(durations),
        mean_seconds=mean(durations),
        median_seconds=median(durations),
        standard_deviation_seconds=stdev(durations) if len(durations) > 1 else 0.0,
    )


def calculate_speedup(sequential_seconds: float, parallel_seconds: float) -> float:
    if not isfinite(sequential_seconds) or not isfinite(parallel_seconds):
        raise ValueError("Execution times must be finite")
    if sequential_seconds <= 0 or parallel_seconds <= 0:
        raise ValueError("Execution times must be positive")
    return sequential_seconds / parallel_seconds


def calculate_efficiency(speedup: float, process_count: int) -> float:
    if not isfinite(speedup) or speedup < 0 or process_count <= 0:
        raise ValueError("Invalid speedup or process count")
    return speedup / process_count

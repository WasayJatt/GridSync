from time import perf_counter


def benchmark(function, scenarios, **kwargs):
    start = perf_counter()
    results = function(scenarios, **kwargs)
    return results, perf_counter() - start


def calculate_speedup(sequential_seconds: float, parallel_seconds: float) -> float:
    if sequential_seconds <= 0 or parallel_seconds <= 0:
        raise ValueError("Execution times must be positive")
    return sequential_seconds / parallel_seconds


def calculate_efficiency(speedup: float, process_count: int) -> float:
    if speedup < 0 or process_count <= 0:
        raise ValueError("Invalid speedup or process count")
    return speedup / process_count

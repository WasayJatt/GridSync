from gridsync.parallel import Scenario, evaluate_parallel, evaluate_sequential
from gridsync.parallel.benchmark import benchmark, calculate_efficiency, calculate_speedup


def main():
    scenarios = [
        Scenario(f"SC-{i:03d}", 80.0 + i, 100.0, 10.0, 0.0, float(i % 8))
        for i in range(1, 101)
    ]
    seq_results, seq_time = benchmark(evaluate_sequential, scenarios)
    par_results, par_time = benchmark(evaluate_parallel, scenarios, max_workers=4)
    if seq_results != par_results:
        raise RuntimeError("Sequential and parallel results differ")
    speedup = calculate_speedup(seq_time, par_time)
    efficiency = calculate_efficiency(speedup, 4)
    print(f"Scenarios: {len(scenarios)}")
    print(f"Sequential: {seq_time:.6f} s")
    print(f"Parallel:   {par_time:.6f} s")
    print(f"Speedup:    {speedup:.3f}")
    print(f"Efficiency (4 processes): {efficiency:.3f}")
    print("This starter workload is lightweight; process overhead may dominate.")


if __name__ == "__main__":
    main()

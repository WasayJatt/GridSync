from gridsync.parallel import (
    Scenario,
    benchmark_repeated,
    calculate_efficiency,
    calculate_speedup,
    evaluate_parallel,
    evaluate_sequential,
)


def main():
    scenarios = [
        Scenario(
            scenario_id=f"SC-{index:03d}",
            generation_mw=80.0 + (index % 45),
            demand_mw=100.0 + (index % 25),
            battery_discharge_mw=10.0,
            external_support_mw=float(index % 8),
            generation_variation_mw=8.0,
            demand_variation_mw=6.0,
            samples=5000,
        )
        for index in range(1, 101)
    ]
    workers = 4
    sequential = benchmark_repeated(evaluate_sequential, scenarios, repeats=3)
    parallel = benchmark_repeated(
        evaluate_parallel, scenarios, repeats=3, max_workers=workers, chunksize=2
    )
    sequential_results = evaluate_sequential(scenarios)
    parallel_results = evaluate_parallel(scenarios, max_workers=workers, chunksize=2)
    if sequential_results != parallel_results:
        raise RuntimeError("Sequential and parallel outputs differ")

    speedup = calculate_speedup(sequential.median_seconds, parallel.median_seconds)
    efficiency = calculate_efficiency(speedup, workers)
    print(f"Scenarios: {len(scenarios)}")
    print(f"Samples per scenario: {scenarios[0].samples}")
    print(f"Sequential median: {sequential.median_seconds:.6f} s")
    print(f"Parallel median ({workers} processes): {parallel.median_seconds:.6f} s")
    print(f"Sequential runs: {sequential.runs_seconds}")
    print(f"Parallel runs: {parallel.runs_seconds}")
    print(f"Speedup: {speedup:.3f}")
    print(f"Parallel efficiency: {efficiency:.3f}")
    print("Sequential and parallel result sets: identical")


if __name__ == "__main__":
    main()

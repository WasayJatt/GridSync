"""Sequential versus parallel benchmark (proposal sections 4.4 and 8.2).

    python scripts/run_parallel_benchmark.py                         # both workloads, p = 1,2,4
    python scripts/run_parallel_benchmark.py --workload contingency --workers 1,2,4,8 --repeats 5
    python scripts/run_parallel_benchmark.py --store data/ISB.sqlite3  # publish to the dashboard

Workloads:
  sweep        deterministic renewable/demand sensitivity sweep (pure Python, CPU-bound)
  contingency  N-1 power-flow studies with pandapower (one run per plan and line outage)

Results are measured on this machine; parallel execution is not assumed to be faster.
Sequential and parallel outputs are compared for equality on every run.
"""

import os

# Pin numerical libraries to one thread *before* numpy/scipy load, so "sequential"
# really is one core and parallel workers do not oversubscribe the CPU.
for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

import argparse  # noqa: E402
import csv  # noqa: E402
import platform  # noqa: E402
import sys  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gridsync.electrical import PlanInput, load_network_spec  # noqa: E402
from gridsync.parallel import (  # noqa: E402
    Scenario,
    benchmark_repeated,
    calculate_efficiency,
    calculate_speedup,
    evaluate_parallel,
    evaluate_sequential,
)
from gridsync.parallel.contingency import (  # noqa: E402
    contingency_tasks,
    run_contingencies_parallel,
    run_contingencies_sequential,
)


def sweep_workload(count: int, samples: int):
    items = [
        Scenario(
            scenario_id=f"SC-{index:03d}",
            generation_mw=80.0 + (index % 45),
            demand_mw=100.0 + (index % 25),
            battery_discharge_mw=10.0,
            external_support_mw=float(index % 8),
            generation_variation_mw=8.0,
            demand_variation_mw=6.0,
            samples=samples,
        )
        for index in range(1, count + 1)
    ]
    return items, evaluate_sequential, evaluate_parallel


def contingency_workload(plans: int):
    spec = load_network_spec(ROOT / "config" / "network.json")
    base = {"ISB": 120.0, "RWP": 95.0, "LHR": 110.0, "KHI": 105.0}
    plan_inputs = [
        PlanInput(f"PLAN-{i:03d}", {k: v * (0.9 + 0.01 * (i % 20)) for k, v in base.items()},
                  transfers=[("RWP", "ISB", 5.0 + i % 10), ("LHR", "ISB", 10.0 + i % 15)])
        for i in range(plans)
    ]
    tasks = contingency_tasks(spec, plan_inputs)
    return tasks, run_contingencies_sequential, run_contingencies_parallel


def warm_pool_benchmark(task_fn, items, workers: int, repeats: int, chunksize: int):
    """Time pool.map on a persistent, pre-started pool (how the nodes run), excluding startup."""
    from concurrent.futures import ProcessPoolExecutor
    from time import perf_counter

    with ProcessPoolExecutor(max_workers=workers) as pool:
        list(pool.map(task_fn, items[:workers]))  # start workers and import dependencies
        durations, results = [], None
        for _ in range(repeats):
            started = perf_counter()
            results = list(pool.map(task_fn, items, chunksize=chunksize))
            durations.append(perf_counter() - started)
    from statistics import median, stdev

    return median(durations), (stdev(durations) if len(durations) > 1 else 0.0), results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workload", choices=["sweep", "contingency", "both"], default="both")
    parser.add_argument("--workers", default="1,2,4")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--scenarios", type=int, default=100)
    parser.add_argument("--samples", type=int, default=50000)
    parser.add_argument("--plans", type=int, default=12)
    parser.add_argument("--chunksize", type=int, default=2)
    parser.add_argument("--csv", default="results/parallel_benchmark.csv")
    parser.add_argument("--store", default=None, help="node SQLite file to publish results to")
    args = parser.parse_args()

    workers = [int(w) for w in args.workers.split(",")]
    workloads = ["sweep", "contingency"] if args.workload == "both" else [args.workload]
    hardware = {"cpu_count": os.cpu_count(), "machine": platform.machine(),
                "processor": platform.processor(), "python": platform.python_version()}
    print(f"Hardware: {hardware}")
    rows = []
    for name in workloads:
        if name == "sweep":
            items, seq_fn, par_fn = sweep_workload(args.scenarios, args.samples)
            from gridsync.parallel import evaluate_scenario as task_fn
        else:
            items, seq_fn, par_fn = contingency_workload(args.plans)
            from gridsync.electrical import validate_contingency as task_fn
        seq_fn(items[:1])  # import/JIT warm-up outside the timed region
        sequential = benchmark_repeated(seq_fn, items, repeats=args.repeats)
        reference = seq_fn(items)
        print(f"\n[{name}] tasks={len(items)} sequential median={sequential.median_seconds:.4f}s "
              f"(sd {sequential.standard_deviation_seconds:.4f})")
        for p in workers:
            parallel = benchmark_repeated(par_fn, items, repeats=args.repeats, max_workers=p,
                                          chunksize=args.chunksize)
            identical = par_fn(items, max_workers=p, chunksize=args.chunksize) == reference
            if not identical:
                raise RuntimeError(f"{name}: parallel results differ from sequential with p={p}")
            warm_median, warm_sd, warm_results = warm_pool_benchmark(task_fn, items, p, args.repeats,
                                                                     args.chunksize)
            if warm_results != reference:
                raise RuntimeError(f"{name}: warm-pool results differ from sequential with p={p}")
            for mode, median_s, sd_s in (("cold_pool", parallel.median_seconds,
                                          parallel.standard_deviation_seconds),
                                         ("warm_pool", warm_median, warm_sd)):
                speedup = calculate_speedup(sequential.median_seconds, median_s)
                efficiency = calculate_efficiency(speedup, p)
                print(f"  p={p} {mode:9s}: median={median_s:.4f}s sd={sd_s:.4f} "
                      f"speedup={speedup:.3f} efficiency={efficiency:.3f} identical={identical}")
                rows.append({
                    "workload": name, "mode": mode, "tasks": len(items), "processes": p,
                    "repeats": args.repeats, "sequential_median_s": sequential.median_seconds,
                    "parallel_median_s": median_s, "parallel_sd_s": sd_s,
                    "speedup": speedup, "efficiency": efficiency, "identical": identical,
                    **{f"hw_{k}": v for k, v in hardware.items()},
                })

    out = ROOT / args.csv
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nWrote {out.relative_to(ROOT)}")

    if args.store:
        from gridsync.storage import SQLiteStore

        with SQLiteStore(args.store) as store:
            store.append_metric_snapshot("benchmark", {"rows": rows, "hardware": hardware})
        print(f"Published to {args.store}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

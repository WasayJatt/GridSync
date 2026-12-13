import pytest

from gridsync.parallel import (
    Scenario,
    calculate_efficiency,
    calculate_speedup,
    evaluate_parallel,
    evaluate_sequential,
    evaluate_scenario,
)


def test_sequential_scenario_evaluation():
    scenarios = [
        Scenario("A", generation_mw=90, demand_mw=100, samples=128),
        Scenario("B", generation_mw=120, demand_mw=100, samples=128),
    ]
    results = evaluate_sequential(scenarios)
    assert results[0].balance_mw == -10
    assert results[0].feasible_basic_balance is False
    assert results[1].balance_mw == 20
    assert results[1].feasible_basic_balance is True


def test_sensitivity_sweep_reports_minimum_and_loss_probability():
    result = evaluate_scenario(
        Scenario(
            "C",
            generation_mw=100,
            demand_mw=95,
            generation_variation_mw=10,
            demand_variation_mw=10,
            samples=512,
        )
    )
    assert result.minimum_balance_mw < result.balance_mw
    assert 0 <= result.loss_of_load_probability <= 1


def test_parallel_results_match_sequential_results():
    scenarios = [
        Scenario(
            f"S-{index}",
            generation_mw=100 + index,
            demand_mw=105,
            generation_variation_mw=5,
            demand_variation_mw=4,
            samples=256,
        )
        for index in range(6)
    ]
    assert evaluate_parallel(scenarios, max_workers=2) == evaluate_sequential(scenarios)


def test_invalid_scenario_and_benchmark_parameters():
    with pytest.raises(ValueError):
        evaluate_scenario(Scenario("bad", 10, 20, samples=0))
    with pytest.raises(ValueError):
        calculate_speedup(0, 1)
    with pytest.raises(ValueError):
        calculate_efficiency(1.0, 0)

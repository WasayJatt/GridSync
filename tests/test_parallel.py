from gridsync.parallel import Scenario, evaluate_sequential


def test_sequential_scenario_evaluation():
    scenarios = [
        Scenario("A", generation_mw=90, demand_mw=100),
        Scenario("B", generation_mw=120, demand_mw=100),
    ]
    results = evaluate_sequential(scenarios)
    assert results[0].balance_mw == -10
    assert results[0].feasible_basic_balance is False
    assert results[1].balance_mw == 20
    assert results[1].feasible_basic_balance is True

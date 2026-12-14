from gridsync.electrical import PlanInput, contingency_cases, load_network_spec, validate_plan

DEMAND = {"ISB": 120.0, "RWP": 95.0, "LHR": 110.0, "KHI": 105.0}


def test_base_case_converges_within_limits():
    spec = load_network_spec("config/network.json")
    result = validate_plan(spec, PlanInput("BASE", DEMAND))
    assert result.valid and result.converged
    assert all(0.95 <= v <= 1.05 for v in result.bus_vm_pu.values())


def test_nearby_transfer_is_valid():
    spec = load_network_spec("config/network.json")
    result = validate_plan(spec, PlanInput("TX", DEMAND, transfers=[("RWP", "ISB", 15.0), ("LHR", "ISB", 15.0)]))
    assert result.valid
    assert result.line_flow_mw["ISB-RWP"] != 0


def test_long_line_overload_is_rejected_with_reason():
    spec = load_network_spec("config/network.json")
    result = validate_plan(spec, PlanInput("TX", DEMAND, transfers=[("KHI", "ISB", 40.0)]))
    assert result.converged and not result.valid
    assert any("LHR-KHI" in r for r in result.reasons)


def test_allocation_above_offer_is_rejected_before_power_flow():
    spec = load_network_spec("config/network.json")
    result = validate_plan(spec, PlanInput("TX", DEMAND, transfers=[("RWP", "ISB", 20.0)],
                                           offered_mw={"RWP": 10.0}))
    assert not result.valid and not result.converged


def test_islanding_contingency_reports_failure_instead_of_raising():
    spec = load_network_spec("config/network.json")
    cases = contingency_cases(spec)
    assert len(cases) == 1 + len(spec.lines)
    islanded = validate_plan(spec, PlanInput("N-1", DEMAND, transfers=[("KHI", "ISB", 10.0)]),
                             frozenset({"LHR-KHI"}))
    assert not islanded.valid
    assert any("KHI" in r and "islanded" in r for r in islanded.reasons)

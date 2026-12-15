import pytest

from gridsync.nodes.battery import Battery
from gridsync.nodes.config import BatteryConfig, RegionConfig, RenewableConfig, load_cluster_config
from gridsync.nodes.grid import Contract, RegionalGrid
from gridsync.nodes.region import RegionalState


def make_battery(**overrides):
    values = dict(capacity_mwh=100, energy_mwh=50, max_charge_mw=20, max_discharge_mw=20,
                  charge_efficiency=0.9, discharge_efficiency=0.8, reserve_mwh=10)
    values.update(overrides)
    return Battery(**values)


def test_battery_energy_equation_matches_proposal_section_6_2():
    battery = make_battery()
    assert battery.next_energy(10, 0, 1.0) == pytest.approx(50 + 0.9 * 10)
    assert battery.next_energy(0, 8, 1.0) == pytest.approx(50 - 8 / 0.8)
    assert battery.next_energy(5, 0, 0.5) == pytest.approx(50 + 0.9 * 5 * 0.5)


def test_battery_enforces_limits_and_reserve():
    battery = make_battery(energy_mwh=14)  # 4 MWh usable above reserve
    assert battery.max_discharge_power_mw(1.0) == pytest.approx(4 * 0.8)
    with pytest.raises(ValueError):
        battery.next_energy(0, 5, 1.0)
    with pytest.raises(ValueError):
        battery.next_energy(25, 0, 1.0)
    with pytest.raises(ValueError):
        battery.next_energy(1, 1, 1.0)
    full = make_battery(energy_mwh=99)
    assert full.max_charge_power_mw(1.0) == pytest.approx(1 / 0.9)


def test_regional_balance_formula_section_6_1():
    state = RegionalState("ISB", generation_mw=90, demand_mw=120, battery_energy_mwh=50,
                          battery_discharge_mw=20, imports_mw=10)
    assert state.power_balance_mw == pytest.approx(90 + 20 + 10 - 120)
    assert state.is_deficit is False
    assert RegionalState("ISB", 90, 120, 50, battery_charge_mw=5).power_balance_mw == pytest.approx(-35)


def region(**overrides) -> RegionConfig:
    values = dict(
        node_id="RWP", name="Rawalpindi", host="127.0.0.1", grpc_port=1, api_port=2,
        generation_mw=110, demand_mw=95, reserve_margin_mw=3,
        battery=BatteryConfig(80, 55, 15, 15, 0.95, 0.95, 10),
        renewable=RenewableConfig(0, 0), peers=("ISB",),
    )
    values.update(overrides)
    return RegionConfig(**values)


def test_holds_prevent_double_offering_and_are_idempotent():
    grid = RegionalGrid(region(), start_interval=3)
    interval = 4
    spare = grid.spare_capacity_mw(interval)
    deliverable = spare - 3
    assert grid.place_hold("TX-1", deliverable - 1, interval, ttl_seconds=10)[0]
    assert grid.place_hold("TX-1", deliverable - 1, interval, ttl_seconds=10)[0]  # duplicate
    ok, reason = grid.place_hold("TX-2", 5, interval, ttl_seconds=10)
    assert not ok and "deliverable" in reason
    assert grid.release_hold("TX-1")
    assert grid.place_hold("TX-2", 5, interval, ttl_seconds=10)[0]


def test_expired_holds_release_capacity():
    grid = RegionalGrid(region(), start_interval=3)
    assert grid.place_hold("TX-1", 5, 4, ttl_seconds=-1)[0]
    assert grid.expire_holds() == ["TX-1"]


def test_contracts_apply_on_dispatch_and_shortage_detection():
    deficit_region = region(node_id="ISB", generation_mw=90, demand_mw=120,
                            battery=BatteryConfig(100, 60, 20, 20, 0.95, 0.95, 10))
    grid = RegionalGrid(deficit_region, start_interval=10)
    need = grid.support_needed_mw(11)
    assert need > 0
    grid.add_contract(Contract("TX-1", "RWP", need, 11, "import"))
    assert grid.support_needed_mw(11) == pytest.approx(0.0, abs=1e-6)
    state = grid.advance()
    assert state.imports_mw == pytest.approx(need)
    assert state.unserved_mw == pytest.approx(0.0, abs=1e-6)
    assert not grid.add_contract(Contract("TX-1", "RWP", need, 11, "import"))


def test_config_loader_reads_all_regions():
    cluster = load_cluster_config("config/regions.json")
    assert set(cluster.regions) == {"ISB", "RWP", "LHR", "KHI"}
    assert [p.node_id for p in cluster.peers_of("ISB", active={"ISB", "LHR"})] == ["LHR"]

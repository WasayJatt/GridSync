"""Electrical validation of proposed operating plans (proposal section 6.4).

validate_plan is a pure, picklable function so it can run in a process pool off
the node's asyncio event loop. It never raises for an infeasible plan: a failed
or non-convergent power flow returns valid=False with reasons.
"""

from dataclasses import asdict, dataclass, field

from .network import NetworkSpec, build_net


@dataclass(slots=True)
class PlanInput:
    """Operating plan for one interval.

    demand_mw: per-region demand.
    base_export_mw: per-region net scheduled export already committed (imports negative).
    transfers: (provider, requester, MW) of the proposal under validation.
    offered_mw: deliverable MW each provider offered, for the reserve constraint.
    """

    transaction_id: str
    demand_mw: dict[str, float]
    base_export_mw: dict[str, float] = field(default_factory=dict)
    transfers: list[tuple[str, str, float]] = field(default_factory=list)
    offered_mw: dict[str, float] = field(default_factory=dict)


@dataclass(slots=True)
class ValidationResult:
    transaction_id: str
    valid: bool
    converged: bool
    reasons: list[str]
    bus_vm_pu: dict[str, float]
    line_loading_percent: dict[str, float]
    line_flow_mw: dict[str, float]
    max_line_loading_percent: float
    losses_mw: float
    contingency: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def net_exports(plan: PlanInput) -> dict[str, float]:
    exports = dict(plan.base_export_mw)
    for provider, requester, mw in plan.transfers:
        exports[provider] = exports.get(provider, 0.0) + mw
        exports[requester] = exports.get(requester, 0.0) - mw
    return exports


def validate_plan(spec: NetworkSpec, plan: PlanInput,
                  excluded_lines: frozenset[str] = frozenset()) -> ValidationResult:
    import pandapower as pp

    reasons: list[str] = []
    known = set(spec.buses)
    for provider, requester, mw in plan.transfers:
        if provider not in known or requester not in known:
            reasons.append(f"Unknown region in transfer {provider}->{requester}")
        if mw <= 0:
            reasons.append(f"Transfer {provider}->{requester} must be positive")
        offered = plan.offered_mw.get(provider)
        if offered is not None and mw > offered + 1e-6:
            reasons.append(f"{provider} allocated {mw:.2f} MW above its deliverable {offered:.2f} MW")
    contingency = ",".join(sorted(excluded_lines)) or None
    if reasons:
        return ValidationResult(plan.transaction_id, False, False, reasons, {}, {}, {}, 0.0, 0.0, contingency)

    net = build_net(spec, plan.demand_mw, net_exports(plan), excluded_lines)
    try:
        pp.runpp(net, algorithm="nr", max_iteration=30, calculate_voltage_angles=True, numba=False)
    except Exception as exc:  # LoadflowNotConverged and numerical failures
        return ValidationResult(
            plan.transaction_id, False, False, [f"Power flow did not converge: {type(exc).__name__}"],
            {}, {}, {}, 0.0, 0.0, contingency,
        )

    bus_names = net.bus["name"]
    # pandapower leaves buses without a path to the slack out of the solution (NaN).
    islanded = sorted(bus_names[i] for i, v in net.res_bus["vm_pu"].items() if v != v)
    if islanded:
        return ValidationResult(
            plan.transaction_id, False, True,
            [f"Bus {bus} is islanded from the slack bus" for bus in islanded],
            {}, {}, {}, 0.0, 0.0, contingency,
        )
    vm = {bus_names[i]: float(v) for i, v in net.res_bus["vm_pu"].items()}
    names = net.line["name"]
    loading = {names[i]: float(v) for i, v in net.res_line["loading_percent"].items()}
    flows = {names[i]: float(v) for i, v in net.res_line["p_from_mw"].items()}
    losses = float(net.res_line["pl_mw"].sum())

    for bus, value in vm.items():
        if value < spec.min_vm_pu - 1e-9 or value > spec.max_vm_pu + 1e-9:
            reasons.append(f"Bus {bus} voltage {value:.3f} pu outside [{spec.min_vm_pu}, {spec.max_vm_pu}]")
    for line, value in loading.items():
        if value > spec.max_line_loading_percent + 1e-9:
            reasons.append(f"Line {line} loading {value:.1f}% exceeds {spec.max_line_loading_percent:.0f}%")
    max_loading = max(loading.values(), default=0.0)
    return ValidationResult(
        plan.transaction_id, not reasons, True, reasons, vm, loading, flows, max_loading, losses, contingency,
    )


def contingency_cases(spec: NetworkSpec) -> list[frozenset[str]]:
    """Base case plus every single-line outage (N-1)."""
    return [frozenset()] + [frozenset({line.name}) for line in spec.lines]


def validate_contingency(args: tuple[NetworkSpec, PlanInput, frozenset[str]]) -> ValidationResult:
    """Process-pool friendly wrapper for N-1 studies."""
    spec, plan, excluded = args
    return validate_plan(spec, plan, excluded)

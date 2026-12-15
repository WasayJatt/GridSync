# Electrical module

Owner: Atif.

This is the shared logical interconnected pandapower model, defined in `config/network.json`. It has one 220 kV bus per region with a load and a local supply. Reactive power is balanced locally, so line flows represent the scheduled inter-regional transfers plus losses. The slack bus is LHR. Lines use a short-line model (no shunt capacitance).

`validate_plan(spec, plan, excluded_lines)` checks:
- the allocation is within each provider's deliverable offer;
- power-flow convergence;
- islanded buses (pandapower silently drops buses with no path to the slack, so the validator reports them);
- bus voltage band, 0.95–1.05 pu;
- line loading, at most 100 %.

It returns a `ValidationResult` with reasons, voltages, loadings, flows and losses. `contingency_cases` and `validate_contingency` support parallel N-1 studies.

This model validates proposed operating plans. It is not the coordination decision-maker or a distributed power-flow solver.

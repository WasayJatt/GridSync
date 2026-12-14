"""Regional node process: wires grid model, networking, coordination, storage,
fault tolerance, parallel evaluation and the embedded read-only monitoring API.

Concurrency model (proposal sections 4.3 and 6.5): every network operation runs
on one asyncio event loop (grpc.aio); CPU-heavy power-flow validation and
scenario evaluation run in a ProcessPoolExecutor so they never block the loop.
"""

import asyncio
import logging
import multiprocessing
import os
import time
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

from gridsync.coordination import CoordinationService
from gridsync.coordination.orchestrator import NegotiationOrchestrator, NegotiationReport
from gridsync.coordination.provider import ProviderPolicy
from gridsync.electrical import PlanInput, ValidationResult, load_network_spec, validate_plan
from gridsync.fault_tolerance import PeerMonitor, PeerState, reconcile_and_store_transaction
from gridsync.networking import (
    FaultInjector,
    LamportClock,
    MetricsRegistry,
    PeerCallError,
    PeerClientPool,
    convert,
    start_server,
)
from gridsync.networking.generated import gridsync_pb2 as pb
from gridsync.parallel import evaluate_scenario
from gridsync.parallel.planner import PlanningInputs, build_candidates, choose_support
from gridsync.storage import SQLiteStore

from . import profiles
from .config import ClusterConfig
from .grid import Contract, RegionalGrid
from .region import RegionalState

log = logging.getLogger(__name__)

_TERMINAL = {"COMMITTED", "REJECTED", "EXPIRED", "VALIDATION_FAILED", "ABORTED"}


def _worker_init() -> None:
    """Pool workers ignore console signals and exit if their node process dies.

    On Windows a hard-killed parent does not take its children with it, so a
    watchdog thread waits on the parent's process sentinel and exits.
    """
    import signal
    import threading

    for name in ("SIGINT", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), signal.SIG_IGN)

    def watch_parent() -> None:
        parent = multiprocessing.parent_process()
        if parent is None:
            return
        parent.join()  # returns once the parent process has exited
        os._exit(0)

    threading.Thread(target=watch_parent, name="parent-watchdog", daemon=True).start()


def default_epoch() -> float:
    """Shared simulation epoch: GRIDSYNC_EPOCH or midnight UTC of the current day."""
    raw = os.getenv("GRIDSYNC_EPOCH")
    if raw:
        return float(raw)
    now = time.time()
    return now - (now % 86400)


class RegionalNode:
    def __init__(
        self,
        cluster: ClusterConfig,
        node_id: str,
        *,
        db_path: str | Path | None = None,
        active_nodes: set[str] | None = None,
        bind_host: str | None = None,
        grpc_port: int | None = None,
        api_port: int | None = None,
        enable_api: bool = True,
        epoch: float | None = None,
        process_workers: int | None = None,
        auto_coordinate: bool = True,
        demand_scale: float | None = None,
        network_config: str | Path | None = None,
    ) -> None:
        self.cluster = cluster
        self.sim = cluster.simulation
        self.region = cluster.region(node_id)
        self.node_id = node_id
        self.epoch = epoch if epoch is not None else default_epoch()
        self.bind_host = bind_host or os.getenv("GRIDSYNC_BIND", "0.0.0.0")
        self.grpc_port = self.region.grpc_port if grpc_port is None else grpc_port
        self.api_port = self.region.api_port if api_port is None else api_port
        self.enable_api = enable_api
        self.auto_coordinate = auto_coordinate
        self.plan_requests = os.getenv("GRIDSYNC_PLAN_REQUESTS", "1") != "0"
        # 0 is meaningful (validate in a thread, no process pool), so test for None explicitly.
        self.process_workers = (
            process_workers if process_workers is not None else int(os.getenv("GRIDSYNC_WORKERS", "2"))
        )
        scale = demand_scale if demand_scale is not None else float(os.getenv("GRIDSYNC_DEMAND_SCALE", "1.0"))

        self.store = SQLiteStore(db_path or Path("data") / f"{node_id}.sqlite3")
        self.clock = LamportClock()
        self.metrics = MetricsRegistry()
        self.faults = FaultInjector.from_env(node_id)
        self.network_spec = load_network_spec(network_config)
        self.grid = RegionalGrid(self.region, start_interval=self.current_interval(),
                                 dt_hours=self.sim.time_step_hours, seed=self.sim.seed, demand_scale=scale)
        self.monitor = PeerMonitor(timeout_seconds=self.sim.heartbeat_timeout_seconds)
        peer_configs = cluster.peers_of(node_id, active_nodes)
        self.peer_addresses = {p.node_id: p.grpc_address for p in peer_configs}
        for peer in self.peer_addresses:
            self.monitor.register_peer(peer)
        self.peers = PeerClientPool(node_id, self.peer_addresses, self.metrics,
                                    default_timeout=self.sim.rpc_timeout_seconds)
        self.peer_status: dict[str, dict] = {}
        self._peer_state: dict[str, PeerState] = {p: PeerState.UNKNOWN for p in self.peer_addresses}
        self.provider = ProviderPolicy(node_id, self.grid, self.store)
        self.service = CoordinationService(validator=lambda p: self.orchestrator.validation_gate(p),
                                           store=self.store)
        self.orchestrator = NegotiationOrchestrator(
            node_id, self.service, self.grid, self.peers, self.healthy_peers,
            validate=self.validate_transfers, validate_many=self.validate_many,
            store=self.store, clock=self.clock, metrics=self.metrics,
            rpc_timeout=self.sim.rpc_timeout_seconds, deadline_seconds=self.sim.transaction_deadline_seconds,
        )
        self.reports: list[NegotiationReport] = []
        self.pool: ProcessPoolExecutor | None = None
        self._server = None
        self._api_server = None
        self._tasks: list[asyncio.Task] = []
        self._negotiation: asyncio.Task | None = None
        self._stopping = asyncio.Event()
        self._draining = False
        self._warmup: asyncio.Task | None = None
        self.started_at = time.time()
        self.bound_grpc_port: int | None = None

    # ----- time ---------------------------------------------------------------
    def current_interval(self, now: float | None = None) -> int:
        elapsed = max(0.0, (now or time.time()) - self.epoch)
        return self.sim.start_hour + int(elapsed // self.sim.tick_seconds)

    def seconds_to_next_interval(self) -> float:
        elapsed = max(0.0, time.time() - self.epoch)
        return self.sim.tick_seconds - (elapsed % self.sim.tick_seconds)

    # ----- NodeHandlers (called by the gRPC servicer) --------------------------
    def current_state(self) -> RegionalState:
        state = self.grid.snapshot()
        state.available_support_mw = self.grid.evaluate_offer(self.grid.interval + 1).available_power_mw
        return state

    def health_label(self) -> str:
        return "HEALTHY"

    async def on_energy_request(self, request: convert.IncomingRequest):
        self._mark_alive(request.requesting_node)
        return self.provider.evaluate_request(
            request.transaction_id, request.requesting_node, request.requested_power_mw,
            request.sim_interval, request.deadline_unix_ms,
        )

    async def on_offer(self, offer: pb.EnergyOffer) -> tuple[bool, str]:
        self.store.append_event("offer_received_async", offer.transaction_id,
                                {"node": self.node_id, "from": offer.offering_node_id,
                                 "available_mw": offer.available_power_mw})
        return True, "Recorded; offers are normally returned by RequestEnergy"

    async def on_proposal(self, proposal, deadline_unix_ms: int, sim_interval: int) -> tuple[bool, str]:
        self._mark_alive(proposal.requesting_node)
        result = self.provider.on_proposal(proposal, deadline_unix_ms, sim_interval)
        return result.accepted, result.reason

    async def on_confirmation(self, transaction_id: str, participant: str, accepted: bool,
                              version: int) -> tuple[bool, str]:
        try:
            self.service.confirm(transaction_id, participant, accepted)
        except (KeyError, ValueError) as exc:
            return False, str(exc)
        return True, "Confirmation recorded"

    async def on_outcome(self, notice: convert.OutcomeNotice) -> tuple[bool, str]:
        self._mark_alive(notice.requesting_node)
        result = self.provider.on_outcome(
            notice.transaction_id, notice.requesting_node, notice.state, notice.version,
            notice.allocations, notice.sim_interval, notice.payload,
        )
        return result.accepted, result.reason

    async def on_heartbeat(self, peer_id: str, status: dict | None) -> None:
        if peer_id in self.peer_addresses:
            self._mark_alive(peer_id, status)

    def get_transaction(self, transaction_id: str) -> dict | None:
        return self.store.get_transaction(transaction_id)

    def list_transactions_involving(self, node_id: str, limit: int) -> list[dict]:
        return self.store.transactions_involving(node_id, limit)

    # ----- peers -----------------------------------------------------------------
    def healthy_peers(self) -> list[str]:
        """Suspected-unavailable peers are excluded from new transactions (section 6.6)."""
        return [h.peer_id for h in self.monitor.list_status() if h.state == PeerState.HEALTHY]

    def _mark_alive(self, peer_id: str, status: dict | None = None) -> None:
        if peer_id not in self.peer_addresses:
            return
        previous = self._peer_state.get(peer_id, PeerState.UNKNOWN)
        last = self.monitor.get_status(peer_id)
        health = self.monitor.heartbeat(peer_id)
        if status:
            self.peer_status[peer_id] = status
        self._peer_state[peer_id] = health.state
        self.store.save_peer_status(peer_id, health.state.value, health.last_seen_unix,
                                    {"missed_for_seconds": 0.0, "status": status or self.peer_status.get(peer_id)})
        if previous != PeerState.HEALTHY:
            downtime = (time.time() - last.last_seen_unix) if last.last_seen_unix else None
            self.store.append_event("peer_available", peer_id, {
                "node": self.node_id, "previous": previous.value, "unavailable_for_seconds": downtime,
            })
            log.info("peer available", extra={"peer": peer_id, "previous": previous.value})
            self._spawn(self.reconcile_with(peer_id, previous))

    async def _heartbeat_loop(self) -> None:
        interval = self.sim.heartbeat_interval_seconds
        while not self._stopping.is_set():
            status = convert.status_to_pb(self.current_state(), self.health_label())

            def build(_peer, status=status):
                return pb.HeartbeatRequest(node_id=self.node_id, sent_at_unix_ms=convert.now_ms(),
                                           lamport=self.clock.tick(), status=status)

            responses = await self.peers.broadcast(self.peer_addresses, "Heartbeat", build,
                                                   timeout=min(interval, self.sim.rpc_timeout_seconds))
            for peer, response in responses.items():
                if isinstance(response, PeerCallError):
                    continue
                self.clock.observe(response.lamport)
                peer_status = convert.status_from_pb(response.status) if response.HasField("status") else None
                self._mark_alive(peer, peer_status)
            await self._sleep(interval)

    async def _timeout_loop(self) -> None:
        while not self._stopping.is_set():
            for health in self.monitor.check_timeouts():
                self._peer_state[health.peer_id] = health.state
                self.metrics.inc("peer_suspicions_total")
                self.store.save_peer_status(health.peer_id, health.state.value, health.last_seen_unix,
                                            {"missed_for_seconds": health.missed_for_seconds})
                self.store.append_event("peer_suspected_unavailable", health.peer_id, {
                    "node": self.node_id,
                    "detection_seconds": health.missed_for_seconds,
                    "timeout_seconds": self.monitor.timeout_seconds,
                })
                log.warning("peer suspected unavailable", extra={"peer": health.peer_id})
            await self._sleep(0.25)

    async def _anti_entropy_loop(self) -> None:
        """Periodic reconciliation with healthy peers repairs outcomes lost to message drops."""
        period = float(os.getenv("GRIDSYNC_ANTI_ENTROPY_SECONDS", "10"))
        while not self._stopping.is_set():
            await self._sleep(period)
            for peer in self.healthy_peers():
                if self._stopping.is_set():
                    break
                await self.reconcile_with(peer, PeerState.HEALTHY, periodic=True)

    async def reconcile_with(self, peer_id: str, previous: PeerState, periodic: bool = False) -> dict:
        """Pull transactions involving this node from a peer and reconcile (section 6.6)."""
        started = time.perf_counter()
        counts = {"REMOTE": 0, "LOCAL": 0, "IDENTICAL": 0, "CONFLICT": 0, "NONE": 0, "applied": 0}
        try:
            response = await self.peers.call(
                peer_id, "ListTransactions",
                pb.SnapshotQuery(requester_node_id=self.node_id, involving_node_id=self.node_id, limit=200),
                retry=True,
            )
        except PeerCallError as exc:
            self.store.append_event("reconciliation_failed", peer_id, {"node": self.node_id, "error": str(exc)})
            return counts
        for snapshot in response.snapshots:
            remote = convert.snapshot_from_pb(snapshot)
            if remote is None:
                continue
            try:
                result = reconcile_and_store_transaction(self.store, remote["transaction_id"], remote)
            except ValueError as exc:
                self.store.append_event("reconciliation_invalid_snapshot", remote["transaction_id"],
                                        {"node": self.node_id, "error": str(exc)})
                continue
            counts[result.decision] += 1
            if result.decision == "REMOTE":
                if remote["state"] == "COMMITTED":
                    counts["applied"] += int(self._apply_recovered_commit(remote["payload"]))
                elif remote["state"] in _TERMINAL:
                    self.grid.release_hold(remote["transaction_id"])
        duration = (time.perf_counter() - started) * 1000.0
        self.metrics.observe_latency("Reconciliation", duration / 1000.0)
        changed = counts["REMOTE"] or counts["CONFLICT"]
        if changed:
            self.metrics.inc("snapshots_recovered_total", counts["REMOTE"])
        if not periodic or changed:
            self.store.append_event("reconciliation_completed", peer_id, {
                "node": self.node_id, "previous_state": previous.value, "duration_ms": duration,
                "periodic": periodic, **counts,
            })
        return counts

    def _apply_recovered_commit(self, payload: dict) -> bool:
        interval = int((payload.get("metadata") or {}).get("sim_interval", payload.get("sim_interval", 0)))
        if interval <= self.grid.interval:
            return False
        requester = payload.get("requesting_node")
        applied = False
        for allocation in payload.get("allocations", []):
            provider, mw = allocation.get("provider_node"), float(allocation.get("allocated_power_mw", 0))
            if provider == self.node_id:
                applied |= self.grid.add_contract(Contract(payload["transaction_id"], requester, mw, interval, "export"))
            elif requester == self.node_id:
                applied |= self.grid.add_contract(Contract(payload["transaction_id"], provider, mw, interval, "import"))
        return applied

    # ----- validation (process pool) -------------------------------------------
    def build_plan(self, transaction_id: str, transfers, offered, interval: int) -> PlanInput:
        demand = {
            region.node_id: profiles.demand_mw(interval, region.demand_mw)
            for region in self.cluster.regions.values()
        }
        demand[self.node_id] = self.grid.demand_mw(interval)
        base_export: dict[str, float] = {}
        for contract in self.grid.contracts():
            if contract.interval != interval:
                continue
            sign = 1.0 if contract.direction == "export" else -1.0
            base_export[self.node_id] = base_export.get(self.node_id, 0.0) + sign * contract.power_mw
            base_export[contract.counterparty] = base_export.get(contract.counterparty, 0.0) - sign * contract.power_mw
        return PlanInput(transaction_id, demand, base_export, list(transfers), dict(offered))

    async def validate_transfers(self, transaction_id, transfers, offered, interval) -> ValidationResult:
        plan = self.build_plan(transaction_id, transfers, offered, interval)
        loop = asyncio.get_running_loop()
        started = time.perf_counter()
        try:
            if self.pool is not None:
                result = await loop.run_in_executor(self.pool, validate_plan, self.network_spec, plan)
            else:
                result = await asyncio.to_thread(validate_plan, self.network_spec, plan)
        except BrokenProcessPool:
            if self._stopping.is_set():
                raise
            log.warning("process pool broken; recreating")
            self.pool = self._new_pool()
            result = await loop.run_in_executor(self.pool, validate_plan, self.network_spec, plan)
        self.metrics.observe_latency("ElectricalValidation", time.perf_counter() - started)
        self.metrics.inc("validations_total")
        self.metrics.inc("validations_failed_total", 0 if result.valid else 1)
        return result

    async def validate_many(self, items) -> list[ValidationResult]:
        return list(await asyncio.gather(*(self.validate_transfers(*item) for item in items)))

    # ----- simulation tick ---------------------------------------------------------
    def _persist_state(self) -> None:
        state = self.current_state()
        record = state.to_record()
        record.update({
            "name": self.region.name,
            "status": "HEALTHY",
            "lamport": self.clock.value,
            "peers": {p: s.value for p, s in self._peer_state.items()},
            "reserve_margin_mw": self.region.reserve_margin_mw,
        })
        self.store.save_node_state(self.node_id, record)
        self.store.append_node_history(self.node_id, state.sim_interval, record)

    async def _tick_loop(self) -> None:
        while not self._stopping.is_set():
            await self._sleep(self.seconds_to_next_interval() + 0.01)
            if self._stopping.is_set():
                break
            target = self.current_interval()
            while self.grid.interval < target:
                self.grid.advance()
            self.grid.expire_holds()
            for transaction_id in self.service.expire_due_transactions():
                self.metrics.inc("transactions_expired_total")
                log.info("transaction expired", extra={"transaction_id": transaction_id})
            self._persist_state()
            if self.auto_coordinate:
                self.maybe_coordinate()

    def maybe_coordinate(self) -> asyncio.Task | None:
        """Step 1: shortage detection for the next interval; start negotiation if needed."""
        if self._draining or (self._negotiation is not None and not self._negotiation.done()):
            return None
        interval = self.grid.interval + 1
        need = self.grid.support_needed_mw(interval)
        if need < self.sim.min_request_mw:
            return None
        self.store.append_event("shortage_detected", None, {
            "node": self.node_id, "interval": interval, "needed_mw": need,
        })
        self._negotiation = self._spawn(self.coordinate(need, interval, plan=self.plan_requests))
        return self._negotiation

    async def plan_support(self, need: float, interval: int) -> float:
        """Parallel scenario evaluation: choose a request robust to forecast uncertainty."""
        inputs = PlanningInputs(
            node_id=self.node_id, interval=interval,
            conventional_mw=self.grid.conventional_mw(interval),
            renewable_mw=self.grid.renewable_mw(interval),
            demand_mw=self.grid.demand_mw(interval),
            contracted_import_mw=self.grid.contracted_mw(interval, "import"),
            contracted_export_mw=self.grid.contracted_mw(interval, "export"),
            battery_discharge_mw=self.grid.battery.max_discharge_power_mw(self.grid.dt_hours),
            deterministic_need_mw=need,
        )
        scenarios = build_candidates(inputs)
        loop = asyncio.get_running_loop()
        if self._warmup is not None and not self._warmup.done():
            # Do not count queueing behind the one-off worker warm-up as planning time.
            await asyncio.shield(self._warmup)
        started = time.perf_counter()
        try:
            if self.pool is not None:
                results = await asyncio.gather(*(loop.run_in_executor(self.pool, evaluate_scenario, s)
                                                 for s in scenarios))
            else:
                results = [evaluate_scenario(s) for s in scenarios]
        except BrokenProcessPool:
            return need
        decision = choose_support(inputs, scenarios, list(results))
        self.metrics.observe_latency("ScenarioPlanning", time.perf_counter() - started)
        self.store.append_event("support_planned", None, {
            "node": self.node_id, "interval": interval, "deterministic_need_mw": need,
            "requested_mw": decision.requested_mw, "lolp": decision.lolp,
            "scenarios": decision.candidates_evaluated, "workers": self.process_workers,
        })
        return decision.requested_mw

    async def coordinate(self, need: float, interval: int, plan: bool = False) -> NegotiationReport:
        if plan:
            need = await self.plan_support(need, interval)
        report = await self.orchestrator.negotiate(need, interval)
        self.reports.append(report)
        del self.reports[:-50]
        log.info("negotiation finished", extra={
            "transaction_id": report.transaction_id, "state": report.state,
            "allocated_mw": report.allocated_mw, "duration_ms": round(report.duration_ms, 1),
        })
        self._persist_state()
        return report

    async def _metrics_loop(self) -> None:
        while not self._stopping.is_set():
            if self.faults.reload():
                self.store.append_event("fault_settings_changed", self.node_id, {
                    "drop_rate": self.faults.settings.drop_rate,
                    "delay_ms": self.faults.settings.delay_ms,
                    "blocked_peers": sorted(self.faults.settings.blocked_peers),
                })
            snapshot = self.metrics.snapshot()
            snapshot.update({"node_id": self.node_id, "lamport": self.clock.value,
                             "uptime_seconds": time.time() - self.started_at})
            self.store.append_metric_snapshot("communication", snapshot)
            await self._sleep(2.0)

    # ----- recovery on startup ------------------------------------------------------
    def _recover_local_state(self) -> None:
        saved = self.store.get_node_state(self.node_id)
        if saved:
            self.grid.restore({"battery_energy_mwh": saved["payload"].get("battery_energy_mwh"),
                               "sim_interval": self.current_interval()})
        aborted = 0
        for record in self.store.transactions_involving(self.node_id, limit=1000):
            payload = dict(record["payload"])
            if record["state"] in _TERMINAL or payload.get("requesting_node") != self.node_id:
                continue
            payload["state"] = "ABORTED"
            payload["version"] = int(record["version"]) + 1
            self.store.save_transaction(record["transaction_id"], "ABORTED", payload, version=payload["version"])
            self.store.append_event("transaction_aborted_on_recovery", record["transaction_id"],
                                    {"node": self.node_id, "previous_state": record["state"]})
            aborted += 1
        self.store.append_event("node_started", self.node_id, {
            "node": self.node_id, "restored_state": bool(saved), "aborted_in_flight": aborted,
            "interval": self.grid.interval,
        })

    # ----- lifecycle ----------------------------------------------------------------
    def _spawn(self, coroutine) -> asyncio.Task:
        task = asyncio.create_task(coroutine)
        self._tasks.append(task)
        task.add_done_callback(lambda t: self._tasks.remove(t) if t in self._tasks else None)
        return task

    async def _sleep(self, seconds: float) -> None:
        try:
            await asyncio.wait_for(self._stopping.wait(), timeout=max(0.0, seconds))
        except TimeoutError:
            pass

    async def start(self) -> None:
        self._recover_local_state()
        if self.process_workers > 0:
            self.pool = self._new_pool()
            # Warm the workers (pandapower import) so the first negotiation is not penalised.
            self._warmup = self._spawn(self._warm_pool())
        self._server, self.bound_grpc_port = await start_server(
            self, f"{self.bind_host}:{self.grpc_port}", self.clock, self.metrics, self.faults,
        )
        self._persist_state()
        for loop in (self._heartbeat_loop, self._timeout_loop, self._tick_loop, self._metrics_loop,
                     self._anti_entropy_loop):
            self._spawn(loop())
        if self.enable_api:
            self._spawn(self._serve_api())
        log.info("node started", extra={"grpc_port": self.bound_grpc_port, "api_port": self.api_port,
                                        "peers": sorted(self.peer_addresses)})

    async def _warm_pool(self) -> None:
        """Import pandapower in every worker; excluded from validation metrics."""
        plan = self.build_plan("WARMUP", [], {}, self.grid.interval)
        loop = asyncio.get_running_loop()
        try:
            await asyncio.gather(*(loop.run_in_executor(self.pool, validate_plan, self.network_spec, plan)
                                   for _ in range(self.process_workers)))
        except Exception:  # warm-up is best effort
            log.debug("pool warm-up failed", exc_info=True)

    def _new_pool(self) -> ProcessPoolExecutor:
        # "spawn" on every OS: forking a process that already runs gRPC threads can
        # deadlock the child (Linux defaults to fork; Windows always spawns).
        return ProcessPoolExecutor(max_workers=self.process_workers, initializer=_worker_init,
                                   mp_context=multiprocessing.get_context("spawn"))

    async def _serve_api(self) -> None:
        import uvicorn

        from gridsync.monitoring.api import create_app

        app = create_app(self.store, context={
            "node_id": self.node_id,
            "name": self.region.name,
            "network": self.network_spec.to_dict(),
            "peers": sorted(self.peer_addresses),
        })
        config = uvicorn.Config(app, host=self.bind_host, port=self.api_port, log_level="warning",
                                lifespan="on")
        self._api_server = uvicorn.Server(config)
        self._api_server.install_signal_handlers = lambda: None
        await self._api_server.serve()

    async def drain(self, timeout: float = 4.0) -> None:
        """Graceful shutdown: start no new negotiations, finish or abort the current one."""
        self._draining = True
        if self._negotiation is not None and not self._negotiation.done():
            try:
                await asyncio.wait_for(asyncio.shield(self._negotiation), timeout=timeout)
            except Exception:  # timeout or failure: fall through to abort below
                pass
        for transaction in self.service.transactions():
            if transaction.state.value in _TERMINAL:
                continue
            self.service.abort(transaction.transaction_id, "Requester shutting down")
            try:
                await asyncio.wait_for(self.orchestrator._notify_outcome(
                    transaction.transaction_id, int(transaction.metadata.get("sim_interval", 0))), timeout=2.0)
            except Exception:  # providers' holds expire on their own
                pass

    async def stop(self) -> None:
        if not self._stopping.is_set():
            await self.drain()
        self._stopping.set()
        if self._api_server is not None:
            self._api_server.should_exit = True
        if self._server is not None:
            await self._server.stop(grace=0.5)
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        await self.peers.close()
        if self.pool is not None:
            self.pool.shutdown(wait=False, cancel_futures=True)
        self.store.append_event("node_stopped", self.node_id, {"node": self.node_id})
        self.store.close()

    async def run_forever(self) -> None:
        await self.start()
        await self._stopping.wait()

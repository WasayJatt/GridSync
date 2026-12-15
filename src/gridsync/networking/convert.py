"""Conversions between Protocol Buffer messages and domain objects."""

import json
import time
from dataclasses import dataclass

from gridsync.coordination import Allocation, AllocationProposal
from gridsync.nodes.region import RegionalState

from .generated import gridsync_pb2 as pb


def now_ms() -> int:
    return int(time.time() * 1000)


@dataclass(frozen=True, slots=True)
class IncomingRequest:
    transaction_id: str
    requesting_node: str
    requested_power_mw: float
    deadline_unix_ms: int
    sim_interval: int


@dataclass(frozen=True, slots=True)
class OutcomeNotice:
    transaction_id: str
    requesting_node: str
    state: str
    version: int
    allocations: tuple[Allocation, ...]
    sim_interval: int
    payload: dict


# ----- status ----------------------------------------------------------------
def status_to_pb(state: RegionalState, status: str = "HEALTHY") -> pb.NodeStatus:
    return pb.NodeStatus(
        node_id=state.node_id,
        generation_mw=state.generation_mw,
        demand_mw=state.demand_mw,
        battery_energy_mwh=state.battery_energy_mwh,
        available_support_mw=state.available_support_mw,
        status=status,
        renewable_mw=state.renewable_mw,
        battery_capacity_mwh=state.battery_capacity_mwh,
        imports_mw=state.imports_mw,
        exports_mw=state.exports_mw,
        power_balance_mw=state.power_balance_mw,
        sim_interval=state.sim_interval,
        battery_discharge_mw=state.battery_discharge_mw,
        battery_charge_mw=state.battery_charge_mw,
    )


def status_from_pb(message: pb.NodeStatus) -> dict:
    return {
        "node_id": message.node_id,
        "generation_mw": message.generation_mw,
        "demand_mw": message.demand_mw,
        "battery_energy_mwh": message.battery_energy_mwh,
        "battery_capacity_mwh": message.battery_capacity_mwh,
        "available_support_mw": message.available_support_mw,
        "renewable_mw": message.renewable_mw,
        "imports_mw": message.imports_mw,
        "exports_mw": message.exports_mw,
        "power_balance_mw": message.power_balance_mw,
        "battery_discharge_mw": message.battery_discharge_mw,
        "battery_charge_mw": message.battery_charge_mw,
        "sim_interval": message.sim_interval,
        "status": message.status,
    }


# ----- negotiation -----------------------------------------------------------
def request_from_pb(message: pb.EnergyRequest) -> IncomingRequest:
    if not message.transaction_id or not message.requesting_node_id:
        raise ValueError("transaction_id and requesting_node_id are required")
    if message.requested_power_mw <= 0:
        raise ValueError("requested_power_mw must be positive")
    return IncomingRequest(
        transaction_id=message.transaction_id,
        requesting_node=message.requesting_node_id,
        requested_power_mw=message.requested_power_mw,
        deadline_unix_ms=message.deadline_unix_ms,
        sim_interval=message.sim_interval,
    )


def allocations_to_pb(allocations) -> list[pb.Allocation]:
    return [
        pb.Allocation(provider_node_id=a.provider_node, allocated_power_mw=a.allocated_power_mw)
        for a in allocations
    ]


def allocations_from_pb(items) -> list[Allocation]:
    return [Allocation(item.provider_node_id, item.allocated_power_mw) for item in items]


def proposal_to_pb(
    proposal: AllocationProposal, deadline_unix_ms: int, sim_interval: int, lamport: int
) -> pb.AllocationProposal:
    return pb.AllocationProposal(
        transaction_id=proposal.transaction_id,
        requesting_node_id=proposal.requesting_node,
        allocations=allocations_to_pb(proposal.allocations),
        proposal_version=proposal.proposal_version,
        requested_power_mw=proposal.requested_power_mw,
        deadline_unix_ms=deadline_unix_ms,
        lamport=lamport,
        sim_interval=sim_interval,
    )


def proposal_from_pb(message: pb.AllocationProposal) -> AllocationProposal:
    allocations = allocations_from_pb(message.allocations)
    requested = message.requested_power_mw or sum(a.allocated_power_mw for a in allocations)
    return AllocationProposal(
        transaction_id=message.transaction_id,
        requesting_node=message.requesting_node_id,
        requested_power_mw=requested,
        allocations=allocations,
        proposal_version=message.proposal_version or 1,
    )


def outcome_to_pb(notice: OutcomeNotice, lamport: int) -> pb.TransactionOutcome:
    return pb.TransactionOutcome(
        transaction_id=notice.transaction_id,
        requesting_node_id=notice.requesting_node,
        state=notice.state,
        version=notice.version,
        allocations=allocations_to_pb(notice.allocations),
        sim_interval=notice.sim_interval,
        lamport=lamport,
        payload_json=json.dumps(notice.payload, sort_keys=True, separators=(",", ":")),
    )


def outcome_from_pb(message: pb.TransactionOutcome) -> OutcomeNotice:
    if not message.transaction_id or not message.state:
        raise ValueError("transaction_id and state are required")
    payload = json.loads(message.payload_json) if message.payload_json else {}
    if not isinstance(payload, dict):
        raise ValueError("payload_json must be an object")
    return OutcomeNotice(
        transaction_id=message.transaction_id,
        requesting_node=message.requesting_node_id,
        state=message.state,
        version=message.version,
        allocations=tuple(allocations_from_pb(message.allocations)),
        sim_interval=message.sim_interval,
        payload=payload,
    )


# ----- snapshots -------------------------------------------------------------
def snapshot_to_pb(record: dict | None) -> pb.TransactionSnapshot:
    if record is None:
        return pb.TransactionSnapshot(found=False)
    return pb.TransactionSnapshot(
        found=True,
        transaction_id=record["transaction_id"],
        state=record["state"],
        version=int(record["version"]),
        payload_json=json.dumps(record["payload"], sort_keys=True, separators=(",", ":")),
    )


def snapshot_from_pb(message: pb.TransactionSnapshot) -> dict | None:
    if not message.found:
        return None
    payload = json.loads(message.payload_json) if message.payload_json else {}
    return {
        "transaction_id": message.transaction_id,
        "state": message.state,
        "version": message.version,
        "payload": payload,
    }

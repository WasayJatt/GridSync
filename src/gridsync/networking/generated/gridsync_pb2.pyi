from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class StatusRequest(_message.Message):
    __slots__ = ("requester_node_id",)
    REQUESTER_NODE_ID_FIELD_NUMBER: _ClassVar[int]
    requester_node_id: str
    def __init__(self, requester_node_id: _Optional[str] = ...) -> None: ...

class NodeStatus(_message.Message):
    __slots__ = ("node_id", "generation_mw", "demand_mw", "battery_energy_mwh", "available_support_mw", "status", "renewable_mw", "battery_capacity_mwh", "imports_mw", "exports_mw", "power_balance_mw", "sim_interval", "battery_discharge_mw", "battery_charge_mw")
    NODE_ID_FIELD_NUMBER: _ClassVar[int]
    GENERATION_MW_FIELD_NUMBER: _ClassVar[int]
    DEMAND_MW_FIELD_NUMBER: _ClassVar[int]
    BATTERY_ENERGY_MWH_FIELD_NUMBER: _ClassVar[int]
    AVAILABLE_SUPPORT_MW_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    RENEWABLE_MW_FIELD_NUMBER: _ClassVar[int]
    BATTERY_CAPACITY_MWH_FIELD_NUMBER: _ClassVar[int]
    IMPORTS_MW_FIELD_NUMBER: _ClassVar[int]
    EXPORTS_MW_FIELD_NUMBER: _ClassVar[int]
    POWER_BALANCE_MW_FIELD_NUMBER: _ClassVar[int]
    SIM_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    BATTERY_DISCHARGE_MW_FIELD_NUMBER: _ClassVar[int]
    BATTERY_CHARGE_MW_FIELD_NUMBER: _ClassVar[int]
    node_id: str
    generation_mw: float
    demand_mw: float
    battery_energy_mwh: float
    available_support_mw: float
    status: str
    renewable_mw: float
    battery_capacity_mwh: float
    imports_mw: float
    exports_mw: float
    power_balance_mw: float
    sim_interval: int
    battery_discharge_mw: float
    battery_charge_mw: float
    def __init__(self, node_id: _Optional[str] = ..., generation_mw: _Optional[float] = ..., demand_mw: _Optional[float] = ..., battery_energy_mwh: _Optional[float] = ..., available_support_mw: _Optional[float] = ..., status: _Optional[str] = ..., renewable_mw: _Optional[float] = ..., battery_capacity_mwh: _Optional[float] = ..., imports_mw: _Optional[float] = ..., exports_mw: _Optional[float] = ..., power_balance_mw: _Optional[float] = ..., sim_interval: _Optional[int] = ..., battery_discharge_mw: _Optional[float] = ..., battery_charge_mw: _Optional[float] = ...) -> None: ...

class EnergyRequest(_message.Message):
    __slots__ = ("transaction_id", "requesting_node_id", "requested_power_mw", "deadline_unix_ms", "lamport", "sent_at_unix_ms", "sim_interval")
    TRANSACTION_ID_FIELD_NUMBER: _ClassVar[int]
    REQUESTING_NODE_ID_FIELD_NUMBER: _ClassVar[int]
    REQUESTED_POWER_MW_FIELD_NUMBER: _ClassVar[int]
    DEADLINE_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    LAMPORT_FIELD_NUMBER: _ClassVar[int]
    SENT_AT_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    SIM_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    transaction_id: str
    requesting_node_id: str
    requested_power_mw: float
    deadline_unix_ms: int
    lamport: int
    sent_at_unix_ms: int
    sim_interval: int
    def __init__(self, transaction_id: _Optional[str] = ..., requesting_node_id: _Optional[str] = ..., requested_power_mw: _Optional[float] = ..., deadline_unix_ms: _Optional[int] = ..., lamport: _Optional[int] = ..., sent_at_unix_ms: _Optional[int] = ..., sim_interval: _Optional[int] = ...) -> None: ...

class EnergyResponse(_message.Message):
    __slots__ = ("transaction_id", "responding_node_id", "can_support", "available_power_mw", "reason", "reserve_power_mw", "lamport")
    TRANSACTION_ID_FIELD_NUMBER: _ClassVar[int]
    RESPONDING_NODE_ID_FIELD_NUMBER: _ClassVar[int]
    CAN_SUPPORT_FIELD_NUMBER: _ClassVar[int]
    AVAILABLE_POWER_MW_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    RESERVE_POWER_MW_FIELD_NUMBER: _ClassVar[int]
    LAMPORT_FIELD_NUMBER: _ClassVar[int]
    transaction_id: str
    responding_node_id: str
    can_support: bool
    available_power_mw: float
    reason: str
    reserve_power_mw: float
    lamport: int
    def __init__(self, transaction_id: _Optional[str] = ..., responding_node_id: _Optional[str] = ..., can_support: _Optional[bool] = ..., available_power_mw: _Optional[float] = ..., reason: _Optional[str] = ..., reserve_power_mw: _Optional[float] = ..., lamport: _Optional[int] = ...) -> None: ...

class EnergyOffer(_message.Message):
    __slots__ = ("transaction_id", "offering_node_id", "available_power_mw", "reserve_power_mw", "lamport")
    TRANSACTION_ID_FIELD_NUMBER: _ClassVar[int]
    OFFERING_NODE_ID_FIELD_NUMBER: _ClassVar[int]
    AVAILABLE_POWER_MW_FIELD_NUMBER: _ClassVar[int]
    RESERVE_POWER_MW_FIELD_NUMBER: _ClassVar[int]
    LAMPORT_FIELD_NUMBER: _ClassVar[int]
    transaction_id: str
    offering_node_id: str
    available_power_mw: float
    reserve_power_mw: float
    lamport: int
    def __init__(self, transaction_id: _Optional[str] = ..., offering_node_id: _Optional[str] = ..., available_power_mw: _Optional[float] = ..., reserve_power_mw: _Optional[float] = ..., lamport: _Optional[int] = ...) -> None: ...

class Allocation(_message.Message):
    __slots__ = ("provider_node_id", "allocated_power_mw")
    PROVIDER_NODE_ID_FIELD_NUMBER: _ClassVar[int]
    ALLOCATED_POWER_MW_FIELD_NUMBER: _ClassVar[int]
    provider_node_id: str
    allocated_power_mw: float
    def __init__(self, provider_node_id: _Optional[str] = ..., allocated_power_mw: _Optional[float] = ...) -> None: ...

class AllocationProposal(_message.Message):
    __slots__ = ("transaction_id", "requesting_node_id", "allocations", "proposal_version", "requested_power_mw", "deadline_unix_ms", "lamport", "sim_interval")
    TRANSACTION_ID_FIELD_NUMBER: _ClassVar[int]
    REQUESTING_NODE_ID_FIELD_NUMBER: _ClassVar[int]
    ALLOCATIONS_FIELD_NUMBER: _ClassVar[int]
    PROPOSAL_VERSION_FIELD_NUMBER: _ClassVar[int]
    REQUESTED_POWER_MW_FIELD_NUMBER: _ClassVar[int]
    DEADLINE_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    LAMPORT_FIELD_NUMBER: _ClassVar[int]
    SIM_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    transaction_id: str
    requesting_node_id: str
    allocations: _containers.RepeatedCompositeFieldContainer[Allocation]
    proposal_version: int
    requested_power_mw: float
    deadline_unix_ms: int
    lamport: int
    sim_interval: int
    def __init__(self, transaction_id: _Optional[str] = ..., requesting_node_id: _Optional[str] = ..., allocations: _Optional[_Iterable[_Union[Allocation, _Mapping]]] = ..., proposal_version: _Optional[int] = ..., requested_power_mw: _Optional[float] = ..., deadline_unix_ms: _Optional[int] = ..., lamport: _Optional[int] = ..., sim_interval: _Optional[int] = ...) -> None: ...

class ProposalConfirmation(_message.Message):
    __slots__ = ("transaction_id", "participant_node_id", "accepted", "reason", "proposal_version", "lamport")
    TRANSACTION_ID_FIELD_NUMBER: _ClassVar[int]
    PARTICIPANT_NODE_ID_FIELD_NUMBER: _ClassVar[int]
    ACCEPTED_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    PROPOSAL_VERSION_FIELD_NUMBER: _ClassVar[int]
    LAMPORT_FIELD_NUMBER: _ClassVar[int]
    transaction_id: str
    participant_node_id: str
    accepted: bool
    reason: str
    proposal_version: int
    lamport: int
    def __init__(self, transaction_id: _Optional[str] = ..., participant_node_id: _Optional[str] = ..., accepted: _Optional[bool] = ..., reason: _Optional[str] = ..., proposal_version: _Optional[int] = ..., lamport: _Optional[int] = ...) -> None: ...

class OperationAck(_message.Message):
    __slots__ = ("accepted", "message", "lamport", "responder_node_id")
    ACCEPTED_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    LAMPORT_FIELD_NUMBER: _ClassVar[int]
    RESPONDER_NODE_ID_FIELD_NUMBER: _ClassVar[int]
    accepted: bool
    message: str
    lamport: int
    responder_node_id: str
    def __init__(self, accepted: _Optional[bool] = ..., message: _Optional[str] = ..., lamport: _Optional[int] = ..., responder_node_id: _Optional[str] = ...) -> None: ...

class TransactionOutcome(_message.Message):
    __slots__ = ("transaction_id", "requesting_node_id", "state", "version", "allocations", "sim_interval", "lamport", "payload_json")
    TRANSACTION_ID_FIELD_NUMBER: _ClassVar[int]
    REQUESTING_NODE_ID_FIELD_NUMBER: _ClassVar[int]
    STATE_FIELD_NUMBER: _ClassVar[int]
    VERSION_FIELD_NUMBER: _ClassVar[int]
    ALLOCATIONS_FIELD_NUMBER: _ClassVar[int]
    SIM_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    LAMPORT_FIELD_NUMBER: _ClassVar[int]
    PAYLOAD_JSON_FIELD_NUMBER: _ClassVar[int]
    transaction_id: str
    requesting_node_id: str
    state: str
    version: int
    allocations: _containers.RepeatedCompositeFieldContainer[Allocation]
    sim_interval: int
    lamport: int
    payload_json: str
    def __init__(self, transaction_id: _Optional[str] = ..., requesting_node_id: _Optional[str] = ..., state: _Optional[str] = ..., version: _Optional[int] = ..., allocations: _Optional[_Iterable[_Union[Allocation, _Mapping]]] = ..., sim_interval: _Optional[int] = ..., lamport: _Optional[int] = ..., payload_json: _Optional[str] = ...) -> None: ...

class HeartbeatRequest(_message.Message):
    __slots__ = ("node_id", "sent_at_unix_ms", "lamport", "status")
    NODE_ID_FIELD_NUMBER: _ClassVar[int]
    SENT_AT_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    LAMPORT_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    node_id: str
    sent_at_unix_ms: int
    lamport: int
    status: NodeStatus
    def __init__(self, node_id: _Optional[str] = ..., sent_at_unix_ms: _Optional[int] = ..., lamport: _Optional[int] = ..., status: _Optional[_Union[NodeStatus, _Mapping]] = ...) -> None: ...

class HeartbeatResponse(_message.Message):
    __slots__ = ("node_id", "received_at_unix_ms", "healthy", "lamport", "status")
    NODE_ID_FIELD_NUMBER: _ClassVar[int]
    RECEIVED_AT_UNIX_MS_FIELD_NUMBER: _ClassVar[int]
    HEALTHY_FIELD_NUMBER: _ClassVar[int]
    LAMPORT_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    node_id: str
    received_at_unix_ms: int
    healthy: bool
    lamport: int
    status: NodeStatus
    def __init__(self, node_id: _Optional[str] = ..., received_at_unix_ms: _Optional[int] = ..., healthy: _Optional[bool] = ..., lamport: _Optional[int] = ..., status: _Optional[_Union[NodeStatus, _Mapping]] = ...) -> None: ...

class TransactionQuery(_message.Message):
    __slots__ = ("transaction_id", "requester_node_id")
    TRANSACTION_ID_FIELD_NUMBER: _ClassVar[int]
    REQUESTER_NODE_ID_FIELD_NUMBER: _ClassVar[int]
    transaction_id: str
    requester_node_id: str
    def __init__(self, transaction_id: _Optional[str] = ..., requester_node_id: _Optional[str] = ...) -> None: ...

class TransactionSnapshot(_message.Message):
    __slots__ = ("found", "transaction_id", "state", "version", "payload_json")
    FOUND_FIELD_NUMBER: _ClassVar[int]
    TRANSACTION_ID_FIELD_NUMBER: _ClassVar[int]
    STATE_FIELD_NUMBER: _ClassVar[int]
    VERSION_FIELD_NUMBER: _ClassVar[int]
    PAYLOAD_JSON_FIELD_NUMBER: _ClassVar[int]
    found: bool
    transaction_id: str
    state: str
    version: int
    payload_json: str
    def __init__(self, found: _Optional[bool] = ..., transaction_id: _Optional[str] = ..., state: _Optional[str] = ..., version: _Optional[int] = ..., payload_json: _Optional[str] = ...) -> None: ...

class SnapshotQuery(_message.Message):
    __slots__ = ("requester_node_id", "involving_node_id", "limit")
    REQUESTER_NODE_ID_FIELD_NUMBER: _ClassVar[int]
    INVOLVING_NODE_ID_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    requester_node_id: str
    involving_node_id: str
    limit: int
    def __init__(self, requester_node_id: _Optional[str] = ..., involving_node_id: _Optional[str] = ..., limit: _Optional[int] = ...) -> None: ...

class TransactionSnapshotList(_message.Message):
    __slots__ = ("snapshots",)
    SNAPSHOTS_FIELD_NUMBER: _ClassVar[int]
    snapshots: _containers.RepeatedCompositeFieldContainer[TransactionSnapshot]
    def __init__(self, snapshots: _Optional[_Iterable[_Union[TransactionSnapshot, _Mapping]]] = ...) -> None: ...

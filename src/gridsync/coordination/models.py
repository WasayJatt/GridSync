from dataclasses import dataclass, field
from enum import StrEnum
from math import isfinite


class TransactionState(StrEnum):
    CREATED = "CREATED"
    REQUESTING_OFFERS = "REQUESTING_OFFERS"
    PROPOSED = "PROPOSED"
    AWAITING_CONFIRMATIONS = "AWAITING_CONFIRMATIONS"
    VALIDATING = "VALIDATING"
    COMMITTED = "COMMITTED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    ABORTED = "ABORTED"


@dataclass(frozen=True, slots=True)
class EnergyRequest:
    transaction_id: str
    requesting_node: str
    requested_power_mw: float
    deadline_seconds: int = 15

    def __post_init__(self) -> None:
        if not self.transaction_id.strip() or not self.requesting_node.strip():
            raise ValueError("transaction_id and requesting_node are required")
        if not isfinite(self.requested_power_mw) or self.requested_power_mw <= 0:
            raise ValueError("Requested power must be a finite positive value")
        if self.deadline_seconds <= 0:
            raise ValueError("deadline_seconds must be positive")


@dataclass(frozen=True, slots=True)
class EnergyOffer:
    transaction_id: str
    offering_node: str
    available_power_mw: float
    reserve_power_mw: float = 0.0
    accepted: bool = True

    def __post_init__(self) -> None:
        if not self.transaction_id.strip() or not self.offering_node.strip():
            raise ValueError("transaction_id and offering_node are required")
        if not isfinite(self.available_power_mw) or not isfinite(self.reserve_power_mw):
            raise ValueError("Power values must be finite")
        if self.available_power_mw < 0 or self.reserve_power_mw < 0:
            raise ValueError("Power values cannot be negative")
        if self.reserve_power_mw > self.available_power_mw:
            raise ValueError("Reserve cannot exceed available power")

    @property
    def deliverable_power_mw(self) -> float:
        if not self.accepted:
            return 0.0
        return max(0.0, self.available_power_mw - self.reserve_power_mw)


@dataclass(frozen=True, slots=True)
class Allocation:
    provider_node: str
    allocated_power_mw: float

    def __post_init__(self) -> None:
        if not self.provider_node.strip():
            raise ValueError("provider_node is required")
        if not isfinite(self.allocated_power_mw) or self.allocated_power_mw <= 0:
            raise ValueError("allocated_power_mw must be finite and positive")


@dataclass(slots=True)
class AllocationProposal:
    transaction_id: str
    requesting_node: str
    requested_power_mw: float
    allocations: list[Allocation] = field(default_factory=list)
    state: TransactionState = TransactionState.PROPOSED
    proposal_version: int = 1

    def __post_init__(self) -> None:
        if not self.transaction_id.strip() or not self.requesting_node.strip():
            raise ValueError("transaction_id and requesting_node are required")
        if not isfinite(self.requested_power_mw) or self.requested_power_mw <= 0:
            raise ValueError("requested_power_mw must be finite and positive")
        if self.proposal_version <= 0:
            raise ValueError("proposal_version must be positive")
        providers = [item.provider_node for item in self.allocations]
        if len(providers) != len(set(providers)):
            raise ValueError("A provider may appear only once in an allocation")
        if self.requesting_node in providers:
            raise ValueError("The requesting node cannot be an allocation provider")
        if sum(item.allocated_power_mw for item in self.allocations) > self.requested_power_mw + 1e-9:
            raise ValueError("Allocation total cannot exceed requested power")

    @property
    def total_allocated_mw(self) -> float:
        return sum(item.allocated_power_mw for item in self.allocations)

    @property
    def remaining_power_mw(self) -> float:
        return max(0.0, self.requested_power_mw - self.total_allocated_mw)

    @property
    def fully_satisfied(self) -> bool:
        return self.total_allocated_mw + 1e-9 >= self.requested_power_mw

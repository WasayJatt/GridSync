from dataclasses import dataclass, field
from enum import StrEnum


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

    def __post_init__(self):
        if not self.transaction_id or not self.requesting_node:
            raise ValueError("transaction_id and requesting_node are required")
        if self.requested_power_mw <= 0 or self.deadline_seconds <= 0:
            raise ValueError("Requested power and deadline must be positive")


@dataclass(frozen=True, slots=True)
class EnergyOffer:
    transaction_id: str
    offering_node: str
    available_power_mw: float
    reserve_power_mw: float = 0.0
    accepted: bool = True

    def __post_init__(self):
        if self.available_power_mw < 0 or self.reserve_power_mw < 0:
            raise ValueError("Power values cannot be negative")
        if self.reserve_power_mw > self.available_power_mw:
            raise ValueError("Reserve cannot exceed available power")

    @property
    def deliverable_power_mw(self):
        return max(0.0, self.available_power_mw - self.reserve_power_mw)


@dataclass(frozen=True, slots=True)
class Allocation:
    provider_node: str
    allocated_power_mw: float


@dataclass(slots=True)
class AllocationProposal:
    transaction_id: str
    requesting_node: str
    requested_power_mw: float
    allocations: list[Allocation] = field(default_factory=list)
    state: TransactionState = TransactionState.PROPOSED

    @property
    def total_allocated_mw(self):
        return sum(item.allocated_power_mw for item in self.allocations)

    @property
    def fully_satisfied(self):
        return self.total_allocated_mw >= self.requested_power_mw

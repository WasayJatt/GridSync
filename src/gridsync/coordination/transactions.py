from dataclasses import dataclass, field
from datetime import UTC, datetime

from .models import AllocationProposal, TransactionState

_TERMINAL_STATES = {
    TransactionState.COMMITTED,
    TransactionState.REJECTED,
    TransactionState.EXPIRED,
    TransactionState.VALIDATION_FAILED,
    TransactionState.ABORTED,
}


@dataclass(slots=True)
class Transaction:
    proposal: AllocationProposal
    deadline_at: datetime | None = None
    participant_confirmations: dict[str, bool] = field(default_factory=dict)
    state: TransactionState = TransactionState.PROPOSED
    version: int = 1
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    events: list[dict] = field(default_factory=list)
    # Application context carried in snapshots (e.g. the simulation interval).
    metadata: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.version <= 0:
            raise ValueError("version must be positive")
        if self.deadline_at is not None and self.deadline_at.tzinfo is None:
            raise ValueError("deadline_at must be timezone-aware")
        self._record("created", {"proposal_version": self.proposal.proposal_version})

    @property
    def transaction_id(self) -> str:
        return self.proposal.transaction_id

    @property
    def required_participants(self) -> set[str]:
        return {item.provider_node for item in self.proposal.allocations}

    def _record(self, event_type: str, details: dict | None = None) -> None:
        self.events.append({
            "event_type": event_type,
            "timestamp": datetime.now(UTC).isoformat(),
            "details": details or {},
        })

    def _touch(self, event_type: str, details: dict | None = None) -> None:
        self.version += 1
        self._record(event_type, details)

    def _expire_if_due(self, now: datetime | None = None) -> bool:
        current = now or datetime.now(UTC)
        if current.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        if self.deadline_at is None or current < self.deadline_at:
            return False
        if self.state in _TERMINAL_STATES:
            return False
        self.state = TransactionState.EXPIRED
        self._touch("expired")
        return True

    def record_confirmation(
        self, participant_node: str, accepted: bool, now: datetime | None = None
    ) -> None:
        if not participant_node:
            raise ValueError("participant_node is required")
        if self._expire_if_due(now):
            raise ValueError("Transaction deadline has expired")
        if self.state not in {TransactionState.PROPOSED, TransactionState.AWAITING_CONFIRMATIONS}:
            raise ValueError(f"Cannot confirm transaction in state {self.state}")
        if participant_node not in self.required_participants:
            raise ValueError(f"{participant_node} is not a proposal participant")

        previous = self.participant_confirmations.get(participant_node)
        if previous is not None:
            if previous == accepted:
                return
            self.participant_confirmations[participant_node] = False
            self.state = TransactionState.REJECTED
            self._touch("conflicting_confirmation", {"participant_node": participant_node})
            raise ValueError("A participant cannot change its recorded confirmation")

        self.participant_confirmations[participant_node] = accepted
        if not accepted:
            self.state = TransactionState.REJECTED
            self._touch("rejected", {"participant_node": participant_node})
            return
        self.state = TransactionState.AWAITING_CONFIRMATIONS
        self._touch("confirmation_received", {"participant_node": participant_node})

    def all_confirmed(self) -> bool:
        required = self.required_participants
        return bool(required) and all(
            self.participant_confirmations.get(node_id) is True for node_id in required
        )

    def mark_validating(self, now: datetime | None = None) -> None:
        if self._expire_if_due(now):
            raise ValueError("Cannot validate an expired transaction")
        if self.state != TransactionState.AWAITING_CONFIRMATIONS or not self.all_confirmed():
            raise ValueError("Cannot validate before all providers confirm")
        if not self.proposal.fully_satisfied:
            raise ValueError("Cannot validate an allocation that does not satisfy the request")
        self.state = TransactionState.VALIDATING
        self._touch("validation_started")

    def commit_after_validation(self, validation_passed: bool) -> None:
        if self.state != TransactionState.VALIDATING:
            raise ValueError("Transaction must be in VALIDATING state")
        self.state = (
            TransactionState.COMMITTED
            if validation_passed
            else TransactionState.VALIDATION_FAILED
        )
        self._touch("committed" if validation_passed else "validation_failed")

    def expire(self, now: datetime | None = None) -> bool:
        return self._expire_if_due(now)

    def abort(self, reason: str = "aborted by coordinator") -> None:
        if self.state in _TERMINAL_STATES:
            raise ValueError(f"Cannot abort terminal transaction in state {self.state}")
        self.state = TransactionState.ABORTED
        self._touch("aborted", {"reason": reason})

    def to_record(self) -> dict:
        return {
            "transaction_id": self.transaction_id,
            "state": self.state.value,
            "version": self.version,
            "proposal_version": self.proposal.proposal_version,
            "requesting_node": self.proposal.requesting_node,
            "requested_power_mw": self.proposal.requested_power_mw,
            "allocations": [
                {"provider_node": item.provider_node, "allocated_power_mw": item.allocated_power_mw}
                for item in self.proposal.allocations
            ],
            "participant_confirmations": dict(self.participant_confirmations),
            "created_at": self.created_at.isoformat(),
            "deadline_at": self.deadline_at.isoformat() if self.deadline_at else None,
            "events": list(self.events),
            "metadata": dict(self.metadata),
        }

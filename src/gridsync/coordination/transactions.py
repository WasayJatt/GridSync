from dataclasses import dataclass, field
from .models import AllocationProposal, TransactionState


@dataclass
class Transaction:
    proposal: AllocationProposal
    participant_confirmations: dict[str, bool] = field(default_factory=dict)
    state: TransactionState = TransactionState.PROPOSED

    def record_confirmation(self, participant_node: str, accepted: bool) -> None:
        if self.state not in {TransactionState.PROPOSED, TransactionState.AWAITING_CONFIRMATIONS}:
            raise ValueError(f"Cannot confirm transaction in state {self.state}")
        self.participant_confirmations[participant_node] = accepted
        self.state = TransactionState.AWAITING_CONFIRMATIONS

    def all_confirmed(self) -> bool:
        required = {item.provider_node for item in self.proposal.allocations}
        return bool(required) and all(self.participant_confirmations.get(n) is True for n in required)

    def mark_validating(self) -> None:
        if not self.all_confirmed():
            raise ValueError("Cannot validate before all providers confirm")
        self.state = TransactionState.VALIDATING

    def commit_after_validation(self, validation_passed: bool) -> None:
        if self.state != TransactionState.VALIDATING:
            raise ValueError("Transaction must be in VALIDATING state")
        self.state = TransactionState.COMMITTED if validation_passed else TransactionState.VALIDATION_FAILED

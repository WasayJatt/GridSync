from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta

from .allocator import allocate_offers
from .models import AllocationProposal, EnergyOffer, EnergyRequest
from .transactions import Transaction


def build_proposal(request: EnergyRequest, offers: Iterable[EnergyOffer]) -> AllocationProposal:
    return AllocationProposal(
        transaction_id=request.transaction_id,
        requesting_node=request.requesting_node,
        requested_power_mw=request.requested_power_mw,
        allocations=allocate_offers(request, offers),
    )


class CoordinationService:
    """Coordinates negotiation state; transport and electrical modelling remain adapters."""

    def __init__(self, validator: Callable[[AllocationProposal], bool], store=None) -> None:
        if validator is None:
            raise ValueError("An electrical validation callback is required")
        self._validator = validator
        self._store = store
        self._transactions: dict[str, Transaction] = {}
        self._persisted_event_counts: dict[str, int] = {}

    def start(self, request: EnergyRequest, offers: Iterable[EnergyOffer],
              metadata: dict | None = None) -> Transaction:
        if request.transaction_id in self._transactions:
            raise ValueError(f"Duplicate transaction_id: {request.transaction_id}")
        proposal = build_proposal(request, offers)
        transaction = Transaction(
            proposal=proposal,
            deadline_at=datetime.now(UTC) + timedelta(seconds=request.deadline_seconds),
            metadata=dict(metadata or {}),
        )
        self._transactions[request.transaction_id] = transaction
        self._persist(transaction)
        return transaction

    def get(self, transaction_id: str) -> Transaction:
        try:
            return self._transactions[transaction_id]
        except KeyError as exc:
            raise KeyError(f"Unknown transaction: {transaction_id}") from exc

    def confirm(self, transaction_id: str, participant_node: str, accepted: bool) -> Transaction:
        transaction = self.get(transaction_id)
        try:
            transaction.record_confirmation(participant_node, accepted)
        finally:
            self._persist(transaction)
        return transaction

    def validate_and_commit(self, transaction_id: str) -> Transaction:
        transaction = self.get(transaction_id)
        transaction.mark_validating()
        self._persist(transaction)
        try:
            valid = bool(self._validator(transaction.proposal))
        except Exception:
            transaction.commit_after_validation(False)
            self._persist(transaction)
            raise
        transaction.commit_after_validation(valid)
        self._persist(transaction)
        return transaction

    def abort(self, transaction_id: str, reason: str) -> Transaction:
        transaction = self.get(transaction_id)
        transaction.abort(reason)
        self._persist(transaction)
        return transaction

    def transactions(self) -> list[Transaction]:
        return list(self._transactions.values())

    def expire_due_transactions(self) -> list[str]:
        expired = []
        for transaction in self._transactions.values():
            if transaction.expire():
                expired.append(transaction.transaction_id)
                self._persist(transaction)
        return expired

    def _persist(self, transaction: Transaction) -> None:
        if self._store is None:
            return
        self._store.save_transaction(
            transaction.transaction_id,
            transaction.state.value,
            transaction.to_record(),
            version=transaction.version,
        )
        count = self._persisted_event_counts.get(transaction.transaction_id, 0)
        for event in transaction.events[count:]:
            self._store.append_event(
                event["event_type"],
                transaction.transaction_id,
                event.get("details", {}),
                timestamp=event.get("timestamp"),
            )
        self._persisted_event_counts[transaction.transaction_id] = len(transaction.events)

from datetime import datetime, timedelta, timezone

import pytest

from gridsync.coordination import (
    CoordinationService,
    EnergyOffer,
    EnergyRequest,
    Transaction,
    TransactionState,
    build_proposal,
)


def make_request(transaction_id="TX-10", power=20.0):
    return EnergyRequest(transaction_id, "ISB", power, deadline_seconds=30)


def make_offers(transaction_id="TX-10"):
    return [
        EnergyOffer(transaction_id, "RWP", 12.0, reserve_power_mw=2.0),
        EnergyOffer(transaction_id, "LHR", 12.0, reserve_power_mw=2.0),
    ]


def test_service_commits_only_after_confirmations_and_validation():
    service = CoordinationService(validator=lambda proposal: proposal.fully_satisfied)
    transaction = service.start(make_request(), make_offers())
    assert transaction.state == TransactionState.PROPOSED
    service.confirm("TX-10", "RWP", True)
    assert transaction.state == TransactionState.AWAITING_CONFIRMATIONS
    with pytest.raises(ValueError):
        service.validate_and_commit("TX-10")
    service.confirm("TX-10", "LHR", True)
    committed = service.validate_and_commit("TX-10")
    assert committed.state == TransactionState.COMMITTED


def test_rejected_provider_rejects_transaction():
    service = CoordinationService(validator=lambda proposal: True)
    service.start(make_request(), make_offers())
    rejected = service.confirm("TX-10", "RWP", False)
    assert rejected.state == TransactionState.REJECTED
    with pytest.raises(ValueError):
        service.validate_and_commit("TX-10")


def test_incomplete_allocation_cannot_be_validated():
    proposal = build_proposal(
        make_request(power=25.0),
        [EnergyOffer("TX-10", "RWP", 10.0)],
    )
    transaction = Transaction(proposal)
    transaction.record_confirmation("RWP", True)
    with pytest.raises(ValueError, match="does not satisfy"):
        transaction.mark_validating()


def test_duplicate_confirmation_is_idempotent_but_conflict_rejects():
    transaction = Transaction(build_proposal(make_request(), make_offers()))
    transaction.record_confirmation("RWP", True)
    version = transaction.version
    transaction.record_confirmation("RWP", True)
    assert transaction.version == version
    with pytest.raises(ValueError, match="cannot change"):
        transaction.record_confirmation("RWP", False)
    assert transaction.state == TransactionState.REJECTED


def test_expired_transaction_cannot_receive_confirmation():
    transaction = Transaction(
        build_proposal(make_request(), make_offers()),
        deadline_at=datetime.now(timezone.utc) - timedelta(seconds=1),
    )
    with pytest.raises(ValueError, match="expired"):
        transaction.record_confirmation("RWP", True)
    assert transaction.state == TransactionState.EXPIRED
    assert transaction.expire() is False


def test_failed_electrical_validation_never_commits():
    service = CoordinationService(validator=lambda proposal: False)
    service.start(make_request(), make_offers())
    service.confirm("TX-10", "RWP", True)
    service.confirm("TX-10", "LHR", True)
    result = service.validate_and_commit("TX-10")
    assert result.state == TransactionState.VALIDATION_FAILED

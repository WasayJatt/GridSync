from gridsync.coordination import (
    CoordinationService,
    EnergyOffer,
    EnergyRequest,
    TransactionState,
)
from gridsync.storage import SQLiteStore


def basic_demo_validator(proposal) -> bool:
    """Demonstration-only allocation check; replace with the shared electrical model."""
    return (
        proposal.fully_satisfied
        and all(item.allocated_power_mw > 0 for item in proposal.allocations)
    )


def main():
    with SQLiteStore(":memory:") as store:
        service = CoordinationService(validator=basic_demo_validator, store=store)
        request = EnergyRequest("TXN-DEMO-001", "ISB", 30.0)
        offers = [
            EnergyOffer("TXN-DEMO-001", "RWP", 15.0),
            EnergyOffer("TXN-DEMO-001", "LHR", 20.0, reserve_power_mw=5.0),
            EnergyOffer("TXN-DEMO-001", "KHI", 10.0, reserve_power_mw=5.0),
        ]
        transaction = service.start(request, offers)
        print(f"Transaction: {transaction.transaction_id}")
        for item in transaction.proposal.allocations:
            print(f"{item.provider_node}: {item.allocated_power_mw:.2f} MW")
        print(f"Total allocated: {transaction.proposal.total_allocated_mw:.2f} MW")
        print(f"Request satisfied: {transaction.proposal.fully_satisfied}")

        for participant in sorted(transaction.required_participants):
            service.confirm(transaction.transaction_id, participant, True)
        completed = service.validate_and_commit(transaction.transaction_id)
        print(f"Final state: {completed.state.value}")
        print(f"Audit events persisted: {len(store.list_events())}")
        print("Note: this demo uses a basic allocation validator, not an electrical power-flow model.")
        assert completed.state == TransactionState.COMMITTED


if __name__ == "__main__":
    main()

from gridsync.coordination import EnergyOffer, EnergyRequest, build_proposal


def main():
    request = EnergyRequest("TXN-DEMO-001", "ISB", 30.0)
    offers = [
        EnergyOffer("TXN-DEMO-001", "RWP", 15.0),
        EnergyOffer("TXN-DEMO-001", "LHR", 20.0, reserve_power_mw=5.0),
        EnergyOffer("TXN-DEMO-001", "KHI", 10.0, reserve_power_mw=5.0),
    ]
    proposal = build_proposal(request, offers)
    print(f"Transaction: {proposal.transaction_id}")
    for item in proposal.allocations:
        print(f"{item.provider_node}: {item.allocated_power_mw:.2f} MW")
    print(f"Total allocated: {proposal.total_allocated_mw:.2f} MW")
    print(f"Request satisfied: {proposal.fully_satisfied}")


if __name__ == "__main__":
    main()

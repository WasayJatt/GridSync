from gridsync.coordination import EnergyOffer, EnergyRequest, build_proposal


def test_allocation_respects_request_and_provider_reserves():
    request = EnergyRequest("TX-1", "ISB", 30.0)
    offers = [
        EnergyOffer("TX-1", "RWP", 15.0),
        EnergyOffer("TX-1", "LHR", 20.0, reserve_power_mw=5.0),
        EnergyOffer("TX-1", "KHI", 10.0, reserve_power_mw=5.0),
    ]
    proposal = build_proposal(request, offers)
    assert proposal.total_allocated_mw == 30.0
    assert proposal.fully_satisfied


def test_ignores_requesting_node_and_wrong_transaction():
    request = EnergyRequest("TX-2", "ISB", 20.0)
    offers = [
        EnergyOffer("TX-2", "ISB", 20.0),
        EnergyOffer("OTHER", "RWP", 20.0),
        EnergyOffer("TX-2", "LHR", 10.0),
    ]
    proposal = build_proposal(request, offers)
    assert proposal.total_allocated_mw == 10.0
    assert not proposal.fully_satisfied

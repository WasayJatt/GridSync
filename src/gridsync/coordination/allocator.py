from collections.abc import Iterable

from .models import Allocation, EnergyOffer, EnergyRequest


def allocate_offers(request: EnergyRequest, offers: Iterable[EnergyOffer]) -> list[Allocation]:
    """Deterministic baseline allocator; not an optimal power-flow solver."""
    eligible = [
        offer for offer in offers
        if offer.transaction_id == request.transaction_id
        and offer.offering_node != request.requesting_node
        and offer.accepted
        and offer.deliverable_power_mw > 0
    ]
    eligible.sort(key=lambda offer: offer.offering_node)

    remaining = request.requested_power_mw
    allocations = []
    for offer in eligible:
        if remaining <= 0:
            break
        amount = min(remaining, offer.deliverable_power_mw)
        if amount > 0:
            allocations.append(Allocation(offer.offering_node, amount))
            remaining -= amount
    return allocations

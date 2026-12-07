from collections.abc import Iterable
from .allocator import allocate_offers
from .models import AllocationProposal, EnergyOffer, EnergyRequest


def build_proposal(request: EnergyRequest, offers: Iterable[EnergyOffer]) -> AllocationProposal:
    return AllocationProposal(
        transaction_id=request.transaction_id,
        requesting_node=request.requesting_node,
        requested_power_mw=request.requested_power_mw,
        allocations=allocate_offers(request, offers),
    )

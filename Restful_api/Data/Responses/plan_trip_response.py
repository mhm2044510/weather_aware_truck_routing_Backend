from dataclasses import dataclass


@dataclass(frozen=True)
class PlanTripResponse:
    tripId: int

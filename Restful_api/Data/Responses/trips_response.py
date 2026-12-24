from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class TripItem:
    """The saved input of a trip. The table has no columns for the daily rest,
    on-duty, weekly limit, weekly period and restart rules."""

    tripId: int
    origin: str  # "Dallas, TX"
    destination: str
    departureDateTime: datetime
    loadWeight: float
    loadUnit: str
    drivingSpeed: float
    drivingSpeedUnit: str
    checkpointInterval: float
    checkpointIntervalUnit: str
    breakInterval: float  # driving hours
    breakDurationMinutes: int
    maxDailyDrivingHours: float
    createdAt: datetime
    recommendedRouteId: int | None  # None when no route can be recommended


@dataclass(frozen=True)
class TripListResponse:
    page: int
    pageSize: int
    totalCount: int
    trips: list[TripItem]

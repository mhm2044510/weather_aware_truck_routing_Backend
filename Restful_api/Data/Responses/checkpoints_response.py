from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class WeatherForecastItem:
    forecastId: int
    forecastTime: datetime
    windSpeed: float | None  # MPH
    rainAmount: float | None  # inches per hour
    snowAmount: float | None  # inches per hour
    fetchedAt: datetime
    providerCode: str


@dataclass(frozen=True)
class RiskItem:
    """Risk level codes, such as LOW or NO_TRAVEL."""

    windRisk: str | None
    rainRisk: str | None
    snowRisk: str | None
    loadRisk: str | None  # None when no load rule applies
    finalRisk: str
    evaluatedAt: datetime


@dataclass(frozen=True)
class CheckpointItem:
    checkpointId: int
    sequenceNumber: int
    distanceFromStart: float  # miles
    latitude: float
    longitude: float
    estimatedArrival: datetime | None
    weatherForecast: WeatherForecastItem | None  # None when there was no forecast
    risk: RiskItem | None  # None when the forecast was missing or incomplete


@dataclass(frozen=True)
class RouteCheckpoints:
    routeId: int
    routeNumber: int
    checkpoints: list[CheckpointItem]


@dataclass(frozen=True)
class CheckpointsResponse:
    tripId: int
    routes: list[RouteCheckpoints]

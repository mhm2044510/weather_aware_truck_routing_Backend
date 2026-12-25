from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class CheckpointWeather:
    """One value per hour of the timeline. None where the forecast is missing."""

    checkpointId: int
    windSpeed: list[float | None]  # MPH
    rainAmount: list[float | None]  # inches per hour
    snowAmount: list[float | None]  # inches per hour


@dataclass(frozen=True)
class RouteWeather:
    routeId: int
    routeNumber: int
    checkpoints: list[CheckpointWeather]


@dataclass(frozen=True)
class TripWeatherResponse:
    tripId: int
    firstForecastTime: datetime  # hour 0, the first full hour from the departure on
    lastHour: int  # each list has the hours from 0 to this one
    # False for a trip saved when only the arrival hours were kept.
    hasHourlyForecasts: bool
    routes: list[RouteWeather]

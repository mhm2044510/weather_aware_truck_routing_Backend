from dataclasses import dataclass


@dataclass(frozen=True)
class RiskSummary:
    noTravelPercentage: float
    severePercentage: float
    highPercentage: float
    moderatePercentage: float
    lowPercentage: float
    percentageWithoutForecast: float


@dataclass(frozen=True)
class RouteItem:
    routeId: int
    routeNumber: int
    distance: float
    distanceUnit: str
    estimatedTravelTimeMinutes: int  # breaks and rests included
    geometry: dict  # GeoJSON LineString, coordinates as [longitude, latitude]
    riskSummary: RiskSummary
    isRecommended: bool
    # NO_TRAVEL or FORECAST_UNAVAILABLE. None when the route can be recommended.
    exclusionReason: str | None


@dataclass(frozen=True)
class RoutesResponse:
    tripId: int
    recommendedRouteId: int | None  # None when no route can be recommended
    routes: list[RouteItem]

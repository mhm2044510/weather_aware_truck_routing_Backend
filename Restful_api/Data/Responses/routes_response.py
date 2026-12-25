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
class RiskMiles:
    """Miles at each risk level. Whole numbers, except the miles without weather
    data, which are never part of another level."""

    noTravel: int
    severe: int
    high: int
    moderate: int
    low: int
    withoutForecast: float  # two decimals


@dataclass(frozen=True)
class RouteItem:
    routeId: int
    routeNumber: int
    distance: float
    distanceUnit: str
    estimatedTravelTimeMinutes: int  # breaks and rests included
    geometry: dict  # GeoJSON LineString, coordinates as [longitude, latitude]
    riskSummary: RiskSummary
    riskMiles: RiskMiles
    # What the ranking compares first: severe plus withoutForecast, because miles
    # without weather data are ranked as if they were Severe.
    rankedSevereMiles: int
    # Mean risklevel.score of all miles: 0 is all Low, 3 is all Severe. Miles without
    # weather data count as 3. None when a part of the route is No Travel.
    averageRisk: float | None
    isRecommended: bool
    # NO_TRAVEL or FORECAST_UNAVAILABLE. None when the route can be recommended.
    exclusionReason: str | None


@dataclass(frozen=True)
class RouteRejection:
    # SLOW, SIMILAR, BACKTRACK, NO_ROAD, PROVIDER or SHORT.
    reason: str
    count: int


@dataclass(frozen=True)
class RouteLimitsItem:
    """The current limits for alternative routes."""

    maxRoutes: int
    maxExtraTimePercentage: float  # driving time, without breaks and rests
    maxSimilarityPercentage: float
    similarityToleranceMiles: float


@dataclass(frozen=True)
class RoutesResponse:
    tripId: int
    recommendedRouteId: int | None  # None when no route can be recommended
    # CURRENT, or PREVIOUS when the trip was planned before the current rules. The
    # figures of a PREVIOUS trip did not decide its recommendation.
    rankingRules: str
    # Largest share of a route that those rules allow without weather data.
    maxMissingForecastPercentage: float
    # Why there are fewer routes than maxRoutes. Empty when there are not, or when the
    # trip was saved before the reasons were.
    routeRejections: list[RouteRejection]
    routeLimits: RouteLimitsItem
    routes: list[RouteItem]

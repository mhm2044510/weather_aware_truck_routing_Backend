from decimal import Decimal

from django.conf import settings
from django.db.models import Exists, OuterRef, Prefetch, Q

from engine.models import Checkpoint, Checkpointrisk, Route, Trip
from engine.services.external.osrm.service import MAX_ROUTES
from engine.services.recommendation.route_recommender import (
    HIGH,
    SEVERE,
    find_exclusion_reason,
    load_severe_score,
    measure_exposure,
)
from engine.services.risk.rules import NO_TRAVEL
from engine.services.route.alternatives import RouteLimits

from ..Data.Responses.routes_response import (
    RiskMiles,
    RiskSummary,
    RouteItem,
    RouteLimitsItem,
    RoutesResponse,
)
from .errors import TripNotFoundError
from .route_note import read_route_note

# Values of rankingRules.
CURRENT = "CURRENT"
PREVIOUS = "PREVIOUS"


class TripRoutesService:
    def get_routes(self, trip_id):
        """Return the saved routes of a trip with their risk summaries."""
        trip = Trip.objects.filter(tripid=trip_id).first()
        if trip is None:
            raise TripNotFoundError(f"Trip {trip_id} does not exist.")
        routes = (
            Route.objects.filter(tripid=trip)
            .select_related("distanceunitid", "routerisksummary")
            .annotate(
                has_no_travel=Exists(self._no_travel_risks()),
            )
            .prefetch_related(Prefetch("checkpoint_set", self._rated_checkpoints()))
            .order_by("routenumber")
        )
        recommended_id = trip.recommendedrouteid_id
        ranking_rules = self._ranking_rules(trip.createdat)
        max_missing = self._max_missing_percentage(ranking_rules)
        severe_score = load_severe_score()
        return RoutesResponse(
            tripId=trip.tripid,
            recommendedRouteId=recommended_id,
            rankingRules=ranking_rules,
            maxMissingForecastPercentage=float(max_missing),
            routeRejections=read_route_note(trip.routenote),
            routeLimits=self._to_limits(RouteLimits.from_settings()),
            routes=[
                self._to_item(route, recommended_id, max_missing, severe_score)
                for route in routes
            ],
        )

    @staticmethod
    def _to_limits(limits):
        return RouteLimitsItem(
            maxRoutes=MAX_ROUTES,
            maxExtraTimePercentage=float(limits.max_extra_time_percent),
            maxSimilarityPercentage=float(limits.max_similarity_percent),
            similarityToleranceMiles=limits.similarity_tolerance_miles,
        )

    @staticmethod
    def _ranking_rules(createdat):
        """The rules that chose the saved recommendation, which is never changed."""
        since = settings.RANKING_RULES_SINCE
        return CURRENT if since is not None and createdat >= since else PREVIOUS

    @staticmethod
    def _max_missing_percentage(ranking_rules):
        # The previous rules excluded a route with any missing weather data.
        if ranking_rules == PREVIOUS:
            return Decimal(0)
        return settings.MAX_MISSING_FORECAST_PERCENT

    @staticmethod
    def _no_travel_risks():
        level = NO_TRAVEL
        return Checkpointrisk.objects.filter(
            Q(windrisklevelid__code=level)
            | Q(rainrisklevelid__code=level)
            | Q(snowrisklevelid__code=level)
            | Q(loadrisklevelid__code=level),
            checkpointid__routeid=OuterRef("pk"),
        )

    @staticmethod
    def _rated_checkpoints():
        return Checkpoint.objects.select_related(
            "checkpointrisk__finalrisklevelid"
        ).order_by("sequencenumber")

    def _to_item(self, route, recommended_id, max_missing, severe_score):
        exposure = self._measure(route.checkpoint_set.all(), severe_score)
        return RouteItem(
            routeId=route.routeid,
            routeNumber=route.routenumber,
            distance=float(route.distance),
            distanceUnit=route.distanceunitid.symbol,
            estimatedTravelTimeMinutes=route.routerisksummary.estimatedtraveltimeminutes,
            geometry=route.geometry,
            riskSummary=self._to_summary(route.routerisksummary, exposure),
            riskMiles=self._to_miles(exposure),
            rankedSevereMiles=exposure.ranked_severe_miles(),
            averageRisk=(
                None if exposure.average_risk is None else float(exposure.average_risk)
            ),
            isRecommended=route.routeid == recommended_id,
            exclusionReason=find_exclusion_reason(
                route.has_no_travel, exposure, max_missing
            ),
        )

    @staticmethod
    def _measure(checkpoints, severe_score):
        """Repeat the Engine's measurement, which is not saved, on the saved risks."""
        risks = [getattr(item, "checkpointrisk", None) for item in checkpoints]
        return measure_exposure(
            [item.distancefromstart for item in checkpoints],
            [risk.finalrisklevelid if risk else None for risk in risks],
            missing_forecast_score=severe_score,
        )

    @staticmethod
    def _to_miles(exposure):
        return RiskMiles(
            noTravel=exposure.whole_miles(NO_TRAVEL),
            severe=exposure.whole_miles(SEVERE),
            high=exposure.whole_miles(HIGH),
            moderate=exposure.whole_miles("MODERATE"),
            low=exposure.whole_miles("LOW"),
            withoutForecast=float(exposure.missing_miles()),
        )

    @staticmethod
    def _to_summary(summary, exposure):
        # The table has no column for the share without a forecast.
        missing = exposure.percentages().get(None, Decimal(0))
        return RiskSummary(
            noTravelPercentage=float(summary.notravelpercentage),
            severePercentage=float(summary.severepercentage),
            highPercentage=float(summary.highpercentage),
            moderatePercentage=float(summary.moderatepercentage),
            lowPercentage=float(summary.lowpercentage),
            percentageWithoutForecast=float(missing),
        )

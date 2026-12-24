from decimal import Decimal

from django.db.models import Exists, OuterRef, Q

from engine.models import Checkpoint, Checkpointrisk, Route, Trip
from engine.services.recommendation.route_recommender import (
    FORECAST_UNAVAILABLE,
    NO_TRAVEL,
)

from ..Data.Responses.routes_response import RiskSummary, RouteItem, RoutesResponse
from .errors import TripNotFoundError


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
                has_missing_risk=Exists(self._checkpoints_without_risk()),
            )
            .order_by("routenumber")
        )
        recommended_id = trip.recommendedrouteid_id
        return RoutesResponse(
            tripId=trip.tripid,
            recommendedRouteId=recommended_id,
            routes=[self._to_item(route, recommended_id) for route in routes],
        )

    @staticmethod
    def _no_travel_risks():
        level = "NO_TRAVEL"
        return Checkpointrisk.objects.filter(
            Q(windrisklevelid__code=level)
            | Q(rainrisklevelid__code=level)
            | Q(snowrisklevelid__code=level)
            | Q(loadrisklevelid__code=level),
            checkpointid__routeid=OuterRef("pk"),
        )

    @staticmethod
    def _checkpoints_without_risk():
        return Checkpoint.objects.filter(
            routeid=OuterRef("pk"), checkpointrisk__isnull=True
        )

    def _to_item(self, route, recommended_id):
        return RouteItem(
            routeId=route.routeid,
            routeNumber=route.routenumber,
            distance=float(route.distance),
            distanceUnit=route.distanceunitid.symbol,
            estimatedTravelTimeMinutes=route.routerisksummary.estimatedtraveltimeminutes,
            geometry=route.geometry,
            riskSummary=self._to_summary(
                route.routerisksummary, route.has_missing_risk
            ),
            isRecommended=route.routeid == recommended_id,
            exclusionReason=self._exclusion_reason(route),
        )

    @staticmethod
    def _exclusion_reason(route):
        """Work out the Engine's reason, which is not saved, from the saved risks.

        A checkpoint with an incomplete forecast has no saved risk, so a
        NO_TRAVEL value there is reported as FORECAST_UNAVAILABLE.
        """
        if route.has_no_travel:
            return NO_TRAVEL
        if route.has_missing_risk:
            return FORECAST_UNAVAILABLE
        return None

    @staticmethod
    def _to_summary(summary, has_missing_risk):
        covered = (
            summary.notravelpercentage
            + summary.severepercentage
            + summary.highpercentage
            + summary.moderatepercentage
            + summary.lowpercentage
        )
        # With a complete forecast, any difference from 100 is only rounding.
        missing = max(100 - covered, Decimal(0)) if has_missing_risk else 0
        return RiskSummary(
            noTravelPercentage=float(summary.notravelpercentage),
            severePercentage=float(summary.severepercentage),
            highPercentage=float(summary.highpercentage),
            moderatePercentage=float(summary.moderatepercentage),
            lowPercentage=float(summary.lowpercentage),
            percentageWithoutForecast=float(missing),
        )

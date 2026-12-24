from django.db.models import Prefetch

from engine.models import Checkpoint, Checkpointrisk, Route, Trip

from ..Data.Responses.checkpoints_response import (
    CheckpointItem,
    CheckpointsResponse,
    RiskItem,
    RouteCheckpoints,
    WeatherForecastItem,
)
from .errors import TripNotFoundError


class TripCheckpointsService:
    def get_checkpoints(self, trip_id):
        """Return the saved checkpoints of a trip, grouped by route."""
        if not Trip.objects.filter(tripid=trip_id).exists():
            raise TripNotFoundError(f"Trip {trip_id} does not exist.")
        return CheckpointsResponse(
            tripId=trip_id,
            routes=[self._to_route(route) for route in self._load_routes(trip_id)],
        )

    @staticmethod
    def _load_routes(trip_id):
        risks = Checkpointrisk.objects.select_related(
            "windrisklevelid",
            "rainrisklevelid",
            "snowrisklevelid",
            "loadrisklevelid",
            "finalrisklevelid",
        )
        checkpoints = Checkpoint.objects.order_by("sequencenumber").prefetch_related(
            "weatherforecast_set", Prefetch("checkpointrisk", queryset=risks)
        )
        return (
            Route.objects.filter(tripid=trip_id)
            .defer("geometry")
            .order_by("routenumber")
            .prefetch_related(Prefetch("checkpoint_set", queryset=checkpoints))
        )

    def _to_route(self, route):
        return RouteCheckpoints(
            routeId=route.routeid,
            routeNumber=route.routenumber,
            checkpoints=[self._to_checkpoint(item) for item in route.checkpoint_set.all()],
        )

    def _to_checkpoint(self, checkpoint):
        risk = getattr(checkpoint, "checkpointrisk", None)
        forecast = self._find_forecast(checkpoint, risk)
        return CheckpointItem(
            checkpointId=checkpoint.checkpointid,
            sequenceNumber=checkpoint.sequencenumber,
            distanceFromStart=float(checkpoint.distancefromstart),
            latitude=float(checkpoint.latitude),
            longitude=float(checkpoint.longitude),
            estimatedArrival=checkpoint.estimatedarrival,
            weatherForecast=self._to_forecast(forecast) if forecast else None,
            risk=self._to_risk(risk) if risk else None,
        )

    @staticmethod
    def _find_forecast(checkpoint, risk):
        """Return the forecast used for the risk. An incomplete forecast has no
        risk, and is returned so the user can see which values exist."""
        forecasts = checkpoint.weatherforecast_set.all()
        if risk:
            used_id = risk.weatherforecastid_id
            return next(item for item in forecasts if item.weatherforecastid == used_id)
        return forecasts[0] if forecasts else None

    @staticmethod
    def _to_forecast(forecast):
        return WeatherForecastItem(
            forecastId=forecast.weatherforecastid,
            forecastTime=forecast.forecasttime,
            windSpeed=_number(forecast.windspeed),
            rainAmount=_number(forecast.rainamount),
            snowAmount=_number(forecast.snowamount),
            fetchedAt=forecast.fetchedat,
            providerCode=forecast.providercode,
        )

    @staticmethod
    def _to_risk(risk):
        return RiskItem(
            windRisk=_code(risk.windrisklevelid),
            rainRisk=_code(risk.rainrisklevelid),
            snowRisk=_code(risk.snowrisklevelid),
            loadRisk=_code(risk.loadrisklevelid),
            finalRisk=risk.finalrisklevelid.code,
            evaluatedAt=risk.evaluatedat,
        )


def _number(value):
    return None if value is None else float(value)


def _code(level):
    return level.code if level else None

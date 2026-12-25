from datetime import timedelta

from engine.models import Checkpoint, Trip, Weatherforecast
from engine.services.external.open_meteo.service import TIMELINE_HOURS, timeline_of

from ..Data.Responses.weather_response import (
    CheckpointWeather,
    RouteWeather,
    TripWeatherResponse,
)
from .errors import TripNotFoundError

HOUR = timedelta(hours=1)


class TripWeatherService:
    def get_weather(self, trip_id):
        """Return the saved hourly forecasts of every checkpoint of a trip."""
        trip = Trip.objects.filter(tripid=trip_id).first()
        if trip is None:
            raise TripNotFoundError(f"Trip {trip_id} does not exist.")
        timeline = timeline_of(trip.departuredatetime)
        forecasts = self._load_forecasts(trip_id, timeline)
        return TripWeatherResponse(
            tripId=trip_id,
            firstForecastTime=timeline[0],
            lastHour=TIMELINE_HOURS,
            hasHourlyForecasts=any(len(hours) > 1 for hours in forecasts.values()),
            routes=self._to_routes(self._load_checkpoints(trip_id), forecasts),
        )

    @staticmethod
    def _load_forecasts(trip_id, timeline):
        """Return {checkpoint ID: {hour: (wind, rain, snow)}}. Plain values, because a
        long trip has tens of thousands of forecasts."""
        rows = Weatherforecast.objects.filter(
            checkpointid__routeid__tripid=trip_id,
            forecasttime__range=(timeline[0], timeline[-1]),
        ).values_list(
            "checkpointid_id", "forecasttime", "windspeed", "rainamount", "snowamount"
        )
        forecasts = {}
        for checkpoint_id, time, *values in rows:
            hour = (time - timeline[0]) // HOUR
            forecasts.setdefault(checkpoint_id, {})[hour] = values
        return forecasts

    @staticmethod
    def _load_checkpoints(trip_id):
        return (
            Checkpoint.objects.filter(routeid__tripid=trip_id)
            .order_by("routeid__routenumber", "sequencenumber")
            .values_list("routeid_id", "routeid__routenumber", "checkpointid")
        )

    def _to_routes(self, checkpoints, forecasts):
        routes = {}
        for route_id, number, checkpoint_id in checkpoints:
            route = routes.setdefault(route_id, RouteWeather(route_id, number, []))
            route.checkpoints.append(
                self._to_checkpoint(checkpoint_id, forecasts.get(checkpoint_id, {}))
            )
        return list(routes.values())

    @staticmethod
    def _to_checkpoint(checkpoint_id, hours):
        missing = (None, None, None)
        rows = [hours.get(hour, missing) for hour in range(TIMELINE_HOURS + 1)]
        wind, rain, snow = (
            [None if value is None else float(value) for value in column]
            for column in zip(*rows, strict=True)
        )
        return CheckpointWeather(checkpoint_id, wind, rain, snow)

"""Open-Meteo service: turns Open-Meteo responses into internal forecasts.

Responsibilities:
- Process Open-Meteo responses and normalize weather data.
- Associate each forecast with its corresponding checkpoint.
- Provide the forecast relevant to each checkpoint's estimated arrival time.
- Provide the forecast of every hour of the trip's timeline at each checkpoint.

Weather is requested after checkpoint generation and ETA calculation, with one
multi-location request for all checkpoints. Split it only when a documented
provider limit requires batching.

Must not calculate route geometry, generate checkpoints or classify risk.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from django.conf import settings

from ..http import ExternalServiceError
from .client import MAX_FORECAST_DAYS, OpenMeteoClient

# The timeline of a trip runs from hour 0, the first full hour from the departure on,
# to this hour.
TIMELINE_HOURS = 48

EXPECTED_UNITS = {"wind_speed_10m": "mp/h", "rain": "inch", "snowfall": "inch"}


@dataclass(frozen=True)
class Forecast:
    """Forecast for the hour in which the truck reaches a checkpoint.

    Rain and snow are inches over that hour, which equals inches per hour.
    A value is None when the provider has none.
    """

    forecast_time: datetime
    wind_speed_mph: Decimal | None
    wind_gusts_mph: Decimal | None
    rain_in_per_hour: Decimal | None
    snow_in_per_hour: Decimal | None
    temperature_f: Decimal | None
    visibility: Decimal | None
    visibility_unit: str | None
    precipitation_probability: Decimal | None


@dataclass(frozen=True)
class CheckpointForecasts:
    arrival: Forecast | None  # None when the ETA is outside the available forecast
    # The timeline in order, without the hours that the provider does not cover.
    hourly: list[Forecast]


def forecast_hour(moment):
    """Round up to a full hour: amounts cover the hour before their time."""
    moment = moment.astimezone(timezone.utc)
    hour = moment.replace(minute=0, second=0, microsecond=0)
    return hour if hour == moment else hour + timedelta(hours=1)


def timeline_of(departuredatetime):
    """The forecast times of hours 0 to TIMELINE_HOURS of a trip."""
    start = forecast_hour(departuredatetime)
    return [start + timedelta(hours=hour) for hour in range(TIMELINE_HOURS + 1)]


class OpenMeteoService:
    def __init__(self, client=None):
        self.client = client or OpenMeteoClient()

    def get_forecasts(self, checkpoints, now=None):
        """Return the forecast at each checkpoint's ETA, in the same order.

        An entry is None when the ETA is outside the available forecast.
        """
        hours = [forecast_hour(item.estimated_arrival) for item in checkpoints]
        responses = self._request_until(max(hours), checkpoints, now)
        return [
            self._forecast_at(response, hour)
            for response, hour in zip(responses, hours, strict=True)
        ]

    def get_trip_forecasts(self, checkpoints, departuredatetime, now=None):
        """Return the arrival and hourly forecasts of each checkpoint, in the same
        order. Both come from the same request."""
        arrivals = [forecast_hour(item.estimated_arrival) for item in checkpoints]
        timeline = timeline_of(departuredatetime)
        responses = self._request_until(max(*arrivals, *timeline), checkpoints, now)
        return [
            self._to_checkpoint_forecasts(response, arrival, timeline)
            for response, arrival in zip(responses, arrivals, strict=True)
        ]

    def _to_checkpoint_forecasts(self, response, arrival, timeline):
        hourly = [self._forecast_at(response, hour) for hour in timeline]
        return CheckpointForecasts(
            arrival=self._forecast_at(response, arrival),
            hourly=[forecast for forecast in hourly if forecast is not None],
        )

    def _request_until(self, latest_hour, checkpoints, now):
        days = self._forecast_days(latest_hour, now or datetime.now(timezone.utc))
        return self._request_all(checkpoints, days)

    def _request_all(self, checkpoints, days):
        coordinates = [(item.latitude, item.longitude) for item in checkpoints]
        size = settings.OPEN_METEO_MAX_LOCATIONS_PER_REQUEST
        responses = []
        for start in range(0, len(coordinates), size):
            batch = coordinates[start : start + size]
            result = self.client.request_forecasts(batch, days)
            if len(result) != len(batch):
                raise ExternalServiceError(
                    "Open-Meteo returned a different number of locations than requested."
                )
            responses.extend(result)
        return responses

    @staticmethod
    def _forecast_days(latest_hour, now):
        """Days needed to cover the latest hour, within the provider's limit."""
        needed = (latest_hour.date() - now.astimezone(timezone.utc).date()).days + 1
        return min(max(needed, 1), MAX_FORECAST_DAYS)

    def _forecast_at(self, response, hour):
        try:
            hourly, units = response["hourly"], response["hourly_units"]
            times = hourly["time"]
        except (KeyError, TypeError) as error:
            raise ExternalServiceError("Open-Meteo returned no hourly data.") from error
        self._check_units(units)

        index = self._index_of(int(hour.timestamp()), times)
        if index is None:
            return None
        return Forecast(
            forecast_time=hour,
            wind_speed_mph=self._value(hourly, "wind_speed_10m", index),
            wind_gusts_mph=self._value(hourly, "wind_gusts_10m", index),
            rain_in_per_hour=self._value(hourly, "rain", index),
            snow_in_per_hour=self._value(hourly, "snowfall", index),
            temperature_f=self._value(hourly, "temperature_2m", index),
            visibility=self._value(hourly, "visibility", index),
            visibility_unit=units.get("visibility"),
            precipitation_probability=self._value(
                hourly, "precipitation_probability", index
            ),
        )

    @staticmethod
    def _index_of(timestamp, times):
        # The times are consecutive hours, so the position follows from the first.
        index = (timestamp - times[0]) // 3600 if times else -1
        return index if 0 <= index < len(times) and times[index] == timestamp else None

    @staticmethod
    def _value(hourly, name, index):
        values = hourly.get(name) or []
        if index >= len(values) or values[index] is None:
            return None
        return Decimal(str(values[index]))

    @staticmethod
    def _check_units(units):
        for name, expected in EXPECTED_UNITS.items():
            if units.get(name) != expected:
                raise ExternalServiceError(
                    f"Open-Meteo returned {name} in {units.get(name)}, not {expected}."
                )

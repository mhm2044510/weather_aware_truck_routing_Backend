"""Open-Meteo service: turns Open-Meteo responses into internal forecasts.

Responsibilities:
- Process Open-Meteo responses and normalize weather data.
- Associate each forecast with its corresponding checkpoint.
- Provide the forecast relevant to each checkpoint's estimated arrival time.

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


class OpenMeteoService:
    def __init__(self, client=None):
        self.client = client or OpenMeteoClient()

    def get_forecasts(self, checkpoints, now=None):
        """Return the forecast at each checkpoint's ETA, in the same order.

        An entry is None when the ETA is outside the available forecast.
        """
        days = self._forecast_days(checkpoints, now or datetime.now(timezone.utc))
        responses = self._request_all(checkpoints, days)
        return [
            self._forecast_at(response, checkpoint.estimated_arrival)
            for response, checkpoint in zip(responses, checkpoints, strict=True)
        ]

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

    def _forecast_days(self, checkpoints, now):
        """Days needed to cover the latest ETA, within the provider's limit."""
        latest = max(self._forecast_hour(item.estimated_arrival) for item in checkpoints)
        needed = (latest.date() - now.astimezone(timezone.utc).date()).days + 1
        return min(max(needed, 1), MAX_FORECAST_DAYS)

    @staticmethod
    def _forecast_hour(moment):
        """Round up to a full hour: amounts cover the hour before their time."""
        moment = moment.astimezone(timezone.utc)
        hour = moment.replace(minute=0, second=0, microsecond=0)
        return hour if hour == moment else hour + timedelta(hours=1)

    def _forecast_at(self, response, arrival):
        try:
            hourly, units = response["hourly"], response["hourly_units"]
            times = hourly["time"]
        except (KeyError, TypeError) as error:
            raise ExternalServiceError("Open-Meteo returned no hourly data.") from error
        self._check_units(units)

        hour = self._forecast_hour(arrival)
        timestamp = int(hour.timestamp())
        if timestamp not in times:
            return None
        index = times.index(timestamp)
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

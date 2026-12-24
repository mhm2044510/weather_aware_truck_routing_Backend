"""Open-Meteo client: HTTP communication with the Open-Meteo Forecast API.

Responsibilities:
- Submit multiple checkpoint coordinates in a single request, within the
  provider's limits.
- Request the required variables: wind speed, wind gusts, rain, snowfall,
  temperature, visibility and precipitation probability.
- Request the required units: wind in MPH, temperature in Fahrenheit,
  precipitation in inches.
- Handle HTTP errors, timeouts and invalid responses.

Must not generate checkpoints, calculate ETAs, classify weather risks or
recommend routes.
"""

from django.conf import settings

from ..http import get_json

PROVIDER = "Open-Meteo"

HOURLY_VARIABLES = (
    "wind_speed_10m",
    "wind_gusts_10m",
    "rain",
    "snowfall",
    "temperature_2m",
    "visibility",
    "precipitation_probability",
)

# Provider limit for forecast_days.
MAX_FORECAST_DAYS = 16


class OpenMeteoClient:
    def __init__(self):
        self.base_url = settings.OPEN_METEO_BASE_URL.rstrip("/")

    def request_forecasts(self, coordinates, forecast_days):
        """Request hourly forecasts for a list of (latitude, longitude) pairs.

        Returns one entry per pair, in the same order.
        """
        params = {
            "latitude": ",".join(f"{latitude:.4f}" for latitude, _ in coordinates),
            "longitude": ",".join(f"{longitude:.4f}" for _, longitude in coordinates),
            "hourly": ",".join(HOURLY_VARIABLES),
            "wind_speed_unit": "mph",
            "temperature_unit": "fahrenheit",
            "precipitation_unit": "inch",
            "timeformat": "unixtime",
            "timezone": "GMT",
            "forecast_days": forecast_days,
        }
        data = get_json(PROVIDER, f"{self.base_url}/v1/forecast", params)
        # A single location comes back as an object instead of a list.
        return data if isinstance(data, list) else [data]

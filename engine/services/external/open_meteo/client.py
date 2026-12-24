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
        self.proxy_url = settings.OPEN_METEO_PROXY_URL.rstrip("/")
        self.proxy_secret = settings.OPEN_METEO_PROXY_SECRET

    def request_forecasts(self, coordinates, forecast_days):
        """Request hourly forecasts through the Cloudflare proxy."""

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

        headers = {
            "Authorization": f"Bearer {self.proxy_secret}",
        }

        data = get_json(
            PROVIDER,
            f"{self.proxy_url}/forecast",
            params,
            headers=headers,
        )

        return data if isinstance(data, list) else [data]

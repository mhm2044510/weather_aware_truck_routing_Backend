"""OSRM client: HTTP communication with the OSRM API.

Responsibilities:
- Submit origin and destination coordinates.
- Request route alternatives when configured.
- Request route geometry and the required route information.
- Handle HTTP errors, timeouts and invalid responses.

Must not generate checkpoints, calculate weather risks, recommend routes or
access the database.
"""

from django.conf import settings

from ..http import ExternalServiceError, get_json

PROVIDER = "OSRM"


class OSRMClient:
    def __init__(self):
        self.base_url = settings.OSRM_BASE_URL.rstrip("/")

    def request_routes(self, origin, destination, max_alternatives):
        """Request the main route and up to max_alternatives other routes."""
        coordinates = ";".join(
            f"{place.longitude:.6f},{place.latitude:.6f}"
            for place in (origin, destination)
        )
        params = {
            "alternatives": max_alternatives or "false",
            "overview": "full",
            "geometries": "geojson",
            "steps": "false",
        }
        url = f"{self.base_url}/route/v1/driving/{coordinates}"
        data = get_json(PROVIDER, url, params)
        if not isinstance(data, dict) or data.get("code") != "Ok":
            raise ExternalServiceError(f"{PROVIDER} returned an unexpected response.")
        return data

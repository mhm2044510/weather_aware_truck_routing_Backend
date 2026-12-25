"""OSRM client: HTTP communication with the OSRM API.

Responsibilities:
- Submit origin and destination coordinates.
- Request route alternatives, or one route through a waypoint.
- Keep the pause between two requests that the public server asks for.
- Request route geometry and the required route information.
- Handle HTTP errors, timeouts and invalid responses.

Must not generate checkpoints, calculate weather risks, recommend routes or
access the database.
"""

from time import monotonic, sleep

from django.conf import settings

from ..http import ExternalServiceError, get_json

PROVIDER = "OSRM"


class OSRMClient:
    _last_request = float("-inf")  # shared by all clients of this process

    def __init__(self):
        self.base_url = settings.OSRM_BASE_URL.rstrip("/")

    def request_routes(self, origin, destination, max_alternatives):
        """Request the main route and up to max_alternatives other routes."""
        return self._request(
            [_position(origin), _position(destination)],
            {"alternatives": max_alternatives or "false"},
        )

    def request_route_via(self, origin, waypoint, destination):
        """Request the route through a waypoint, given as (longitude, latitude)."""
        # OSRM offers no alternatives with a waypoint. The truck may not turn around
        # there, so that the route passes by instead of coming back the same way.
        return self._request(
            [_position(origin), waypoint, _position(destination)],
            {"alternatives": "false", "continue_straight": "true"},
        )

    def _request(self, positions, options):
        coordinates = ";".join(
            f"{longitude:.6f},{latitude:.6f}" for longitude, latitude in positions
        )
        params = options | {
            "overview": "full",
            "geometries": "geojson",
            "steps": "false",
        }
        self._wait_for_turn()
        url = f"{self.base_url}/route/v1/driving/{coordinates}"
        data = get_json(PROVIDER, url, params)
        if not isinstance(data, dict) or data.get("code") != "Ok":
            raise ExternalServiceError(f"{PROVIDER} returned an unexpected response.")
        return data

    @staticmethod
    def _wait_for_turn():
        pause = settings.OSRM_SECONDS_BETWEEN_REQUESTS
        wait = OSRMClient._last_request + pause - monotonic()
        if wait > 0:
            sleep(wait)
        OSRMClient._last_request = monotonic()


def _position(place):
    return place.longitude, place.latitude

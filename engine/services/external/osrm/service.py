"""OSRM service: turns OSRM responses into internal route data.

Responsibilities:
- Process OSRM responses and normalize route information.
- Extract route distance, duration, geometry and alternatives.
- Return route information in a consistent internal format.

Must not generate checkpoints, evaluate risk or select the safest route.
"""

from dataclasses import dataclass
from decimal import Decimal

from ..http import ExternalServiceError
from .client import OSRMClient

METERS_PER_MILE = Decimal("1609.344")

# The database allows route numbers 1 to 3 (ck_route_routenumber).
MAX_ROUTES = 3

# A waypoint farther from every road is on water or in the wilderness.
MAX_MILES_TO_ROAD = 5


@dataclass(frozen=True)
class RouteData:
    route_number: int
    distance_miles: Decimal
    api_duration_seconds: int
    geometry: dict  # GeoJSON LineString, coordinates as [longitude, latitude]


class OSRMService:
    def __init__(self, client=None):
        self.client = client or OSRMClient()

    def get_routes(self, origin, destination):
        """Return the main route followed by the alternatives OSRM found."""
        response = self.client.request_routes(origin, destination, MAX_ROUTES - 1)
        routes = response.get("routes") or []
        if not routes:
            raise ExternalServiceError("OSRM returned no routes.")
        return [
            self._to_route(number, item)
            for number, item in enumerate(routes[:MAX_ROUTES], start=1)
        ]

    def get_route_via(self, origin, waypoint, destination):
        """Return the route through a waypoint, given as (longitude, latitude), or
        None when there is no road near it."""
        try:
            response = self.client.request_route_via(origin, waypoint, destination)
        except ExternalServiceError as error:
            if error.status_code == 400:  # NoRoute or NoSegment
                return None
            raise
        routes = response.get("routes") or []
        if not routes or self._is_far_from_road(response):
            return None
        return self._to_route(1, routes[0])

    @staticmethod
    def _is_far_from_road(response):
        """OSRM moves a waypoint to the nearest road, even across a lake."""
        waypoints = response.get("waypoints") or []
        moved = waypoints[1].get("distance", 0) if len(waypoints) > 1 else 0
        return Decimal(str(moved)) / METERS_PER_MILE > MAX_MILES_TO_ROAD

    @staticmethod
    def _to_route(number, item):
        try:
            return RouteData(
                route_number=number,
                distance_miles=Decimal(str(item["distance"])) / METERS_PER_MILE,
                api_duration_seconds=round(item["duration"]),
                geometry={
                    "type": "LineString",
                    "coordinates": item["geometry"]["coordinates"],
                },
            )
        except (KeyError, TypeError) as error:
            raise ExternalServiceError("OSRM returned an incomplete route.") from error

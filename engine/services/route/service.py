"""Route service: route-related processing.

Responsibilities:
- Coordinate route retrieval through the OSRM integration layer.
- Look for further distinct routes when OSRM offers fewer than the maximum.
- Provide route information to the checkpoint processing layer.

Must not call external APIs directly, calculate weather risks or make final
route recommendations.
"""

from collections import Counter
from dataclasses import dataclass, replace

from django.conf import settings

from ..external.http import ExternalServiceError
from ..external.osrm.service import MAX_ROUTES, OSRMService, RouteData
from .alternatives import (
    BACKTRACKS,
    NO_ROAD,
    PROVIDER_FAILED,
    TRIP_TOO_SHORT,
    RouteLimits,
    RouteSelection,
)


@dataclass(frozen=True)
class RouteOptions:
    routes: list[RouteData]  # one to MAX_ROUTES, the fastest first
    # Reason -> number of routes that were rejected for it. Explains why there are
    # fewer than MAX_ROUTES routes, and is empty when there are not.
    rejections: dict[str, int]


class RouteService:
    def __init__(self, osrm_service=None, limits=None, max_waypoint_requests=None):
        self.osrm_service = osrm_service or OSRMService()
        self.limits = limits or RouteLimits.from_settings()
        if max_waypoint_requests is None:
            max_waypoint_requests = settings.ROUTE_MAX_WAYPOINT_REQUESTS
        self.max_waypoint_requests = max_waypoint_requests

    def get_routes(self, origin, destination):
        """Return the distinct routes between two locations."""
        return self.find_routes(origin, destination).routes

    def find_routes(self, origin, destination):
        """Return the distinct routes and why there are not more of them."""
        offered = self.osrm_service.get_routes(origin, destination)
        fastest = min(route.api_duration_seconds for route in offered)
        selection = RouteSelection(offered[0], fastest, self.limits)
        rejected = Counter(filter(None, map(selection.consider, offered[1:])))
        if len(selection.routes) < MAX_ROUTES:
            rejected += self._search(selection, origin, destination)
        complete = len(selection.routes) == MAX_ROUTES
        return RouteOptions(
            routes=self._number(selection.routes),
            rejections={} if complete else dict(rejected),
        )

    @staticmethod
    def _number(routes):
        ordered = sorted(routes, key=lambda route: route.api_duration_seconds)
        return [replace(route, route_number=i) for i, route in enumerate(ordered, start=1)]

    def _search(self, selection, origin, destination):
        """Add routes through waypoints until there are enough. Return the reasons
        of the rejected ones."""
        waypoints = selection.waypoints()
        if not waypoints:
            return Counter([TRIP_TOO_SHORT])
        rejected = Counter()
        self._requests_left = self.max_waypoint_requests
        for waypoint in waypoints:
            if len(selection.routes) == MAX_ROUTES or self._requests_left <= 0:
                break
            try:
                reason = self._try_waypoint(selection, origin, waypoint, destination)
            except ExternalServiceError:
                # The trip still has its other routes. Do not wait for more failures.
                rejected[PROVIDER_FAILED] += 1
                break
            if reason:
                rejected[reason] += 1
        return rejected

    def _try_waypoint(self, selection, origin, waypoint, destination):
        route = self._request_via(origin, waypoint, destination)
        if route is None:
            return NO_ROAD
        detour = selection.find_detour(route)
        if detour and self._requests_left > 0:
            # The waypoint is off the route. Pass by instead of driving to it and back.
            route = self._request_via(origin, detour, destination)
            detour = route is None or selection.find_detour(route)
        if detour:
            return BACKTRACKS
        return selection.consider(route)

    def _request_via(self, origin, waypoint, destination):
        self._requests_left -= 1
        return self.osrm_service.get_route_via(origin, waypoint, destination)

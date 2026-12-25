"""Route alternatives: rules for routes that are worth comparing.

Responsibilities:
- Decide whether a route differs enough from the others and is not too slow.
- Propose waypoints beside the main route, always the same ones for a trip.

Must not call external APIs, evaluate weather risk or recommend routes.
"""

from dataclasses import dataclass
from decimal import Decimal
from math import cos, radians

from django.conf import settings

from .geometry import (
    MILES_PER_DEGREE,
    SAMPLE_MILES,
    find_backtracking,
    miles_between,
    sample_path,
    similarity,
)

# Why a route was not accepted.
TOO_SLOW = "SLOW"
TOO_SIMILAR = "SIMILAR"
BACKTRACKS = "BACKTRACK"  # leaves the road and returns the same way
NO_ROAD = "NO_ROAD"  # no road near the waypoint
PROVIDER_FAILED = "PROVIDER"
TRIP_TOO_SHORT = "SHORT"  # a waypoint would lie within the tolerance

# Waypoints as (share of the way, offset to the left). The offset is a share of the
# straight distance between origin and destination, and negative to the right.
WAYPOINTS = (
    (0.5, 0.15),
    (0.5, -0.15),
    (0.5, 0.25),
    (0.5, -0.25),
    (0.35, 0.2),
    (0.35, -0.2),
)


@dataclass(frozen=True)
class RouteLimits:
    max_extra_time_percent: Decimal  # driving time over the fastest route
    max_similarity_percent: Decimal
    similarity_tolerance_miles: float
    max_backtrack_miles: float

    @classmethod
    def from_settings(cls):
        return cls(
            max_extra_time_percent=settings.ROUTE_MAX_EXTRA_TIME_PERCENT,
            max_similarity_percent=settings.ROUTE_MAX_SIMILARITY_PERCENT,
            similarity_tolerance_miles=settings.ROUTE_SIMILARITY_TOLERANCE_MILES,
            max_backtrack_miles=settings.ROUTE_MAX_BACKTRACK_MILES,
        )


class RouteSelection:
    """The routes accepted so far, starting with the main one."""

    def __init__(self, main, fastest_seconds, limits):
        self.limits = limits
        self.fastest_seconds = fastest_seconds
        self.main_path = sample_path(main.geometry["coordinates"])
        self.routes = [main]
        self._paths = [self.main_path]

    def consider(self, route):
        """Accept the route and return None, or return why it is rejected."""
        if self._is_too_slow(route):
            return TOO_SLOW
        path = sample_path(route.geometry["coordinates"])
        if any(self._is_too_similar(path, other) for other in self._paths):
            return TOO_SIMILAR
        self.routes.append(route)
        self._paths.append(path)
        return None

    def _is_too_slow(self, route):
        extra = route.api_duration_seconds - self.fastest_seconds
        return extra * 100 > self.fastest_seconds * self.limits.max_extra_time_percent

    def _is_too_similar(self, path, other):
        shared = similarity(path, other, self.limits.similarity_tolerance_miles)
        return shared * 100 > self.limits.max_similarity_percent

    def find_detour(self, route):
        """Return where the route leaves a road to which it later returns the same
        way, or None when it hardly does."""
        path = sample_path(route.geometry["coordinates"])
        twice = find_backtracking(path)
        if len(twice) * SAMPLE_MILES <= self.limits.max_backtrack_miles:
            return None
        return path[twice[0]]

    def waypoints(self):
        """Return points to the left and right of the main route.

        Points within the tolerance are left out: a route through them would
        count as the same route.
        """
        start, end = self.main_path[0], self.main_path[-1]
        straight = miles_between(start, end)
        return [
            self._waypoint(share, offset, start, end)
            for share, offset in WAYPOINTS
            if abs(offset) * straight > self.limits.similarity_tolerance_miles
        ]

    def _waypoint(self, share, offset, start, end):
        longitude, latitude = self.main_path[round(share * (len(self.main_path) - 1))]
        # The trip's direction on a flat map, turned by 90 degrees to the left.
        shrink = cos(radians((start[1] + end[1]) / 2))
        east = (end[0] - start[0]) * shrink * MILES_PER_DEGREE
        north = (end[1] - start[1]) * MILES_PER_DEGREE
        left_east, left_north = -north * offset, east * offset
        return (
            longitude + left_east / (MILES_PER_DEGREE * cos(radians(latitude))),
            latitude + left_north / MILES_PER_DEGREE,
        )

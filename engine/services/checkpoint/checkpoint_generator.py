"""Checkpoint generator: divides a route into checkpoints.

Responsibilities:
- Receive the route geometry and checkpoint_distance_miles.
- Divide the route into checkpoints at that distance.
- Generate geographic coordinates for each checkpoint.
- Always include the origin and the destination, even when the last stretch
  is shorter than the distance.
- Preserve the checkpoint order and return the checkpoints.

checkpoint_distance_miles is always an input, always in miles. Do not add a
unit parameter and do not hardcode the distance.

Must not call the weather API, evaluate risks or recommend routes.
"""

from bisect import bisect_right
from dataclasses import dataclass
from decimal import Decimal
from itertools import accumulate, pairwise
from math import asin, cos, radians, sin, sqrt

EARTH_RADIUS_MILES = 3958.7613


@dataclass(frozen=True)
class RouteCheckpoint:
    sequence_number: int
    distance_from_start_miles: Decimal
    latitude: float
    longitude: float


class CheckpointGenerator:
    def generate(self, route, checkpoint_distance_miles):
        """Return the ordered checkpoints of a route, origin and destination included."""
        interval = Decimal(str(checkpoint_distance_miles))
        if interval <= 0:
            raise ValueError("checkpoint_distance_miles must be greater than zero.")
        total = route.distance_miles
        if total <= 0:
            raise ValueError("The route has no distance to divide into checkpoints.")

        coordinates = route.geometry["coordinates"]
        lengths = self._cumulative_lengths(coordinates)
        return [
            self._checkpoint_at(number, distance, total, coordinates, lengths)
            for number, distance in enumerate(self._distances(total, interval), start=1)
        ]

    @staticmethod
    def _distances(total, interval):
        distances = []
        distance = Decimal(0)
        while distance < total:
            distances.append(distance)
            distance += interval
        return [*distances, total]

    def _cumulative_lengths(self, coordinates):
        steps = (self._miles_between(a, b) for a, b in pairwise(coordinates))
        return list(accumulate(steps, initial=0.0))

    @staticmethod
    def _miles_between(start, end):
        """Great-circle distance between two [longitude, latitude] points."""
        lon1, lat1, lon2, lat2 = map(radians, (*start[:2], *end[:2]))
        a = (
            sin((lat2 - lat1) / 2) ** 2
            + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
        )
        return 2 * EARTH_RADIUS_MILES * asin(sqrt(a))

    def _checkpoint_at(self, number, distance, total, coordinates, lengths):
        # The drawn line and OSRM's distance differ slightly, so the position is
        # found by the share of the route covered.
        target = float(distance / total) * lengths[-1]
        longitude, latitude = self._interpolate(target, coordinates, lengths)
        return RouteCheckpoint(
            sequence_number=number,
            distance_from_start_miles=distance,
            latitude=round(latitude, 7),
            longitude=round(longitude, 7),
        )

    @staticmethod
    def _interpolate(target, coordinates, lengths):
        if target >= lengths[-1]:
            return coordinates[-1][:2]
        index = bisect_right(lengths, target) - 1
        start, end = coordinates[index], coordinates[index + 1]
        share = (target - lengths[index]) / (lengths[index + 1] - lengths[index])
        return (
            start[0] + (end[0] - start[0]) * share,
            start[1] + (end[1] - start[1]) * share,
        )

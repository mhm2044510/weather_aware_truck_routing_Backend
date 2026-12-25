"""Geometry helpers for comparing the paths of routes.

Coordinates are GeoJSON positions, [longitude, latitude]. Over the few miles that
matter here, a flat map with a corrected longitude is exact enough.
"""

from bisect import bisect_right
from collections import defaultdict
from itertools import accumulate, pairwise
from math import cos, floor, hypot, pi, radians

from ..checkpoint.checkpoint_generator import EARTH_RADIUS_MILES

MILES_PER_DEGREE = EARTH_RADIUS_MILES * pi / 180

# Paths are compared at points this far apart.
SAMPLE_MILES = 1.0

# A path is back on its own road when it passes this close to an earlier point,
# after at least RETURN_MILES of driving. A little more than half of SAMPLE_MILES,
# because the points of both directions rarely lie side by side.
SAME_ROAD_MILES = 0.6
RETURN_MILES = 3


def miles_between(start, end):
    east = (end[0] - start[0]) * cos(radians((start[1] + end[1]) / 2))
    return hypot(east, end[1] - start[1]) * MILES_PER_DEGREE


def sample_path(coordinates, spacing=SAMPLE_MILES):
    """Return points along a line, at equal distances, with both ends included."""
    steps = [miles_between(a, b) for a, b in pairwise(coordinates)]
    lengths = list(accumulate(steps, initial=0.0))
    points = []
    for number in range(int(lengths[-1] / spacing) + 1):
        target = number * spacing
        index = min(bisect_right(lengths, target), len(steps)) - 1
        share = (target - lengths[index]) / steps[index] if steps[index] else 0.0
        start, end = coordinates[index], coordinates[index + 1]
        points.append(
            (
                start[0] + (end[0] - start[0]) * share,
                start[1] + (end[1] - start[1]) * share,
            )
        )
    return [*points, tuple(coordinates[-1][:2])]


class _Grid:
    """Points in square cells, so that only the nearby ones are compared."""

    def __init__(self, points, reach):
        self.points = points
        self.reach = reach
        self.height = reach / MILES_PER_DEGREE
        # Wide enough for the reach at the point farthest from the equator.
        farthest = max(abs(latitude) for _, latitude in points)
        self.width = self.height / cos(radians(min(farthest + 1, 85)))
        self.cells = defaultdict(list)
        for index, point in enumerate(points):
            self.cells[self._cell(point)].append(index)

    def _cell(self, point):
        return floor(point[0] / self.width), floor(point[1] / self.height)

    def near(self, point):
        """Yield the index of every point within reach."""
        column, row = self._cell(point)
        for x in (column - 1, column, column + 1):
            for y in (row - 1, row, row + 1):
                for index in self.cells.get((x, y), ()):
                    if miles_between(point, self.points[index]) <= self.reach:
                        yield index


def similarity(path, other, tolerance_miles):
    """Share (0 to 1) of two sampled paths that lies within the tolerance.

    Counted in both directions, and the larger share counts. So a route that
    contains all of a shorter one is similar to it, and not only the reverse.
    """
    return max(
        _share_near(path, other, tolerance_miles),
        _share_near(other, path, tolerance_miles),
    )


def _share_near(path, other, tolerance_miles):
    grid = _Grid(other, tolerance_miles)
    near = sum(any(True for _ in grid.near(point)) for point in path)
    return near / len(path)


def find_backtracking(path):
    """Return the indexes of the points where the path is on a road twice."""
    grid = _Grid(path, SAME_ROAD_MILES)
    apart = RETURN_MILES / SAMPLE_MILES
    return [
        index
        for index, point in enumerate(path)
        if any(abs(index - other) >= apart for other in grid.near(point))
    ]

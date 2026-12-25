"""Tests of the search for distinct routes. OSRM is always simulated here."""

from decimal import Decimal
from math import cos, radians
from unittest.mock import Mock

from django.test import SimpleTestCase, override_settings

from engine.services.external.http import ExternalServiceError
from engine.services.external.osrm.service import RouteData
from engine.services.route.alternatives import RouteLimits, RouteSelection
from engine.services.route.geometry import (
    MILES_PER_DEGREE,
    find_backtracking,
    miles_between,
    sample_path,
    similarity,
)
from engine.services.route.service import RouteService

from .factories import location

LATITUDE = 35
HOUR = 3600


def at(east, north):
    """The position this many miles from a point in Oklahoma."""
    return [
        -100 + east / (MILES_PER_DEGREE * cos(radians(LATITUDE))),
        LATITUDE + north / MILES_PER_DEGREE,
    ]


def path(*points):
    return [at(east, north) for east, north in points]


def arch(height, length=400):
    """Up, along and down again, so that only the ends are near the straight road."""
    side = min(abs(height), length / 4)
    return path((0, 0), (side, height), (length - side, height), (length, 0))


STRAIGHT = path((0, 0), (400, 0))


def data(coordinates, hours=6.0, number=1):
    return RouteData(
        route_number=number,
        distance_miles=Decimal(400),
        api_duration_seconds=round(hours * HOUR),
        geometry={"type": "LineString", "coordinates": coordinates},
    )


class GeometryTests(SimpleTestCase):
    def test_samples_are_one_mile_apart(self):
        points = sample_path(path((0, 0), (10.5, 0)))
        self.assertEqual(len(points), 12)
        self.assertAlmostEqual(miles_between(points[3], points[4]), 1, places=3)
        self.assertEqual(points[-1], tuple(at(10.5, 0)))

    def test_the_tolerance_is_five_miles(self):
        road = sample_path(STRAIGHT)
        for offset, shared in ((0, 1), (4.9, 1), (5.1, 0)):
            beside = sample_path(path((0, offset), (400, offset)))
            self.assertAlmostEqual(similarity(road, beside, 5), shared, places=2)
        beside = sample_path(path((0, 8), (400, 8)))
        self.assertAlmostEqual(similarity(road, beside, 10), 1, places=2)

    def test_the_shared_part_is_measured_by_distance(self):
        # The same road for 300 of 400 miles, then a branch.
        branch = sample_path(path((0, 0), (300, 0), (400, 100)))
        self.assertAlmostEqual(similarity(sample_path(STRAIGHT), branch, 5), 0.76, places=1)

    def test_a_route_that_contains_a_shorter_one_is_similar_to_it(self):
        longer = sample_path(path((0, 0), (400, 0), (400, 400), (410, 400), (410, 0)))
        self.assertEqual(similarity(sample_path(STRAIGHT), longer, 5), 1)

    def test_the_tolerance_is_the_same_in_every_direction(self):
        north = sample_path(path((0, 0), (0, 200)))
        for offset, shared in ((4.9, 1), (5.2, 0)):
            beside = sample_path(path((offset, 0), (offset, 200)))
            self.assertAlmostEqual(similarity(north, beside, 5), shared, places=1)

    def test_out_and_back_is_found(self):
        spur = path((0, 0), (200, 0), (200, 20), (200, 0), (400, 0))
        twice = find_backtracking(sample_path(spur))
        self.assertGreater(len(twice), 30)
        self.assertEqual(find_backtracking(sample_path(arch(60))), [])


class SelectionTests(SimpleTestCase):
    def selection(self, main=STRAIGHT, **limits):
        values = {
            "max_extra_time_percent": Decimal(25),
            "max_similarity_percent": Decimal(70),
            "similarity_tolerance_miles": 5,
            "max_backtrack_miles": 3,
        } | limits
        return RouteSelection(data(main), 6 * HOUR, RouteLimits(**values))

    def test_the_time_limit_itself_is_allowed(self):
        for hours, reason in ((7.5, None), (7.51, "SLOW")):
            found = self.selection().consider(data(arch(60), hours))
            self.assertEqual(found, reason, hours)

    def test_the_similarity_limit(self):
        # A branch that leaves the main road after this many of its 400 miles.
        def leaving_after(miles):
            return data(path((0, 0), (miles, 0), (miles + 30, 60), (400, 200)))

        self.assertIsNone(self.selection().consider(leaving_after(200)))
        self.assertEqual(self.selection().consider(leaving_after(320)), "SIMILAR")
        # 280 of 400 miles are 70%. Leaving to the side adds the 5 miles of the
        # tolerance, so these are about 69.5% and 72.5%.
        flat = [at(0, 0), at(273, 0), at(273, 100), at(400, 100)]
        self.assertIsNone(self.selection().consider(data(flat)))
        flat = [at(0, 0), at(285, 0), at(285, 100), at(400, 100)]
        self.assertEqual(self.selection().consider(data(flat)), "SIMILAR")

    def test_limits_are_configurable(self):
        slow, near = data(arch(60), 7), data(path((0, 0), (300, 0), (400, 200)))
        strict = self.selection(max_extra_time_percent=Decimal(10))
        self.assertEqual(strict.consider(slow), "SLOW")
        loose = self.selection(max_similarity_percent=Decimal(90))
        self.assertIsNone(loose.consider(near))
        self.assertEqual(self.selection().consider(near), "SIMILAR")
        with override_settings(ROUTE_MAX_EXTRA_TIME_PERCENT=Decimal(40)):
            self.assertEqual(RouteLimits.from_settings().max_extra_time_percent, 40)

    def test_a_route_is_compared_with_every_accepted_one(self):
        selection = self.selection()
        self.assertIsNone(selection.consider(data(arch(60))))
        self.assertEqual(selection.consider(data(arch(62))), "SIMILAR")
        self.assertIsNone(selection.consider(data(arch(-60))))

    def test_waypoints_lie_on_both_sides_and_are_always_the_same(self):
        points = self.selection().waypoints()
        self.assertEqual(points, self.selection().waypoints())
        middle = at(200, 0)
        left, right = points[0], points[1]
        self.assertAlmostEqual(miles_between(middle, left), 60, delta=1)
        self.assertAlmostEqual(miles_between(middle, right), 60, delta=1)
        self.assertGreater(left[1], LATITUDE)
        self.assertLess(right[1], LATITUDE)

    def test_short_trips_have_no_waypoints_within_the_tolerance(self):
        self.assertEqual(self.selection(path((0, 0), (15, 0))).waypoints(), [])
        self.assertEqual(len(self.selection(path((0, 0), (30, 0))).waypoints()), 4)


class RouteServiceTests(SimpleTestCase):
    def find(self, offered, via=(), requests=6):
        """offered: OSRM's own routes. via: its answers for the waypoints, in order."""
        self.osrm = Mock()
        self.osrm.get_routes.return_value = offered
        self.osrm.get_route_via.side_effect = [*via]
        service = RouteService(self.osrm, max_waypoint_requests=requests)
        return service.find_routes(location(), location())

    def test_three_distinct_routes_need_no_search(self):
        result = self.find([data(STRAIGHT), data(arch(60), 6.5), data(arch(-60), 7)])
        self.assertEqual(len(result.routes), 3)
        self.assertEqual(result.rejections, {})
        self.osrm.get_route_via.assert_not_called()

    def test_two_routes_are_completed_with_one_waypoint(self):
        result = self.find([data(STRAIGHT), data(arch(60), 6.5)], [data(arch(-60), 7)])
        self.assertEqual(len(result.routes), 3)
        self.assertEqual(self.osrm.get_route_via.call_count, 1)

    def test_one_route_is_completed_from_both_sides(self):
        result = self.find([data(STRAIGHT)], [data(arch(60), 7), data(arch(-60), 6.5)])
        self.assertEqual([item.route_number for item in result.routes], [1, 2, 3])
        hours = [item.api_duration_seconds / HOUR for item in result.routes]
        self.assertEqual(hours, [6, 6.5, 7])

    def test_duplicates_from_osrm_are_removed_and_replaced(self):
        same = data(STRAIGHT, 6.1)
        result = self.find([data(STRAIGHT), same, data(arch(60), 6.5)], [data(arch(-60))])
        self.assertEqual(len(result.routes), 3)
        self.assertNotIn(6.1 * HOUR, [i.api_duration_seconds for i in result.routes])

    def test_the_reasons_are_counted_when_routes_are_missing(self):
        via = [data(arch(60), 9), data(arch(-60), 9), data(STRAIGHT), None, None, None]
        result = self.find([data(STRAIGHT)], via)
        self.assertEqual(len(result.routes), 1)
        self.assertEqual(result.rejections, {"SLOW": 2, "SIMILAR": 1, "NO_ROAD": 3})

    def test_a_detour_to_the_waypoint_is_replaced_by_passing_by(self):
        spur = path((0, 0), (100, 60), (200, 60), (200, 80), (200, 60), (300, 60), (400, 0))
        clean = data(arch(60), 7)
        result = self.find([data(STRAIGHT), data(arch(-60))], [data(spur, 7), clean])
        self.assertEqual(len(result.routes), 3)
        self.assertEqual(result.routes[-1].geometry, clean.geometry)
        # The second request passes where the first one left the road.
        waypoint = self.osrm.get_route_via.call_args.args[1]
        self.assertLess(miles_between(waypoint, at(200, 60)), 2)

    def test_a_route_that_still_backtracks_is_rejected(self):
        spur = data(path((0, 0), (200, 60), (200, 90), (200, 60), (400, 0)), 7)
        result = self.find([data(STRAIGHT)], [spur] * 6)
        self.assertEqual(result.rejections, {"BACKTRACK": 3})
        self.assertEqual(self.osrm.get_route_via.call_count, 6)

    def test_the_number_of_requests_is_limited(self):
        result = self.find([data(STRAIGHT)], [None] * 6, requests=2)
        self.assertEqual(self.osrm.get_route_via.call_count, 2)
        self.assertEqual(result.rejections, {"NO_ROAD": 2})
        self.find([data(STRAIGHT)], requests=0)
        self.osrm.get_route_via.assert_not_called()

    def test_a_failure_during_the_search_keeps_the_routes(self):
        result = self.find([data(STRAIGHT)], [ExternalServiceError("x"), data(arch(60))])
        self.assertEqual(len(result.routes), 1)
        self.assertEqual(result.rejections, {"PROVIDER": 1})
        self.assertEqual(self.osrm.get_route_via.call_count, 1)

    def test_a_trip_that_is_too_short(self):
        result = self.find([data(path((0, 0), (15, 0)), 0.3)])
        self.assertEqual(result.rejections, {"SHORT": 1})

    def test_the_first_request_still_reports_its_failure(self):
        self.osrm = Mock()
        self.osrm.get_routes.side_effect = ExternalServiceError("x")
        with self.assertRaises(ExternalServiceError):
            RouteService(self.osrm).find_routes(location(), location())

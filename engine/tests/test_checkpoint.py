from datetime import datetime, timedelta
from decimal import Decimal

from django.test import SimpleTestCase

from engine.services.checkpoint.checkpoint_generator import (
    CheckpointGenerator,
    RouteCheckpoint,
)
from engine.services.checkpoint.eta_calculator import ETACalculator

from .factories import DEPARTURE, driving_rules, route


class CheckpointGeneratorTests(SimpleTestCase):
    def distances(self, miles, interval):
        points = CheckpointGenerator().generate(route(miles), interval)
        self.assertEqual(
            [p.sequence_number for p in points], list(range(1, len(points) + 1))
        )
        return [p.distance_from_start_miles for p in points]

    def test_origin_intervals_and_short_last_stretch(self):
        self.assertEqual(self.distances("105", 25), [0, 25, 50, 75, 100, 105])

    def test_destination_on_an_interval_is_not_repeated(self):
        self.assertEqual(self.distances("100", 50), [0, 50, 100])

    def test_interval_longer_than_the_route(self):
        self.assertEqual(self.distances("30", 50), [0, 30])

    def test_positions_follow_the_route(self):
        # East, then north; the middle point is repeated as real data can do.
        line = ((-100.0, 0.0), (-99.0, 0.0), (-99.0, 0.0), (-99.0, 1.0))
        points = CheckpointGenerator().generate(route("200", coordinates=line), 50)
        expected = [(0, -100), (0, -99.5), (0, -99), (0.5, -99), (1, -99)]
        for point, (latitude, longitude) in zip(points, expected, strict=True):
            self.assertAlmostEqual(point.latitude, latitude, places=4)
            self.assertAlmostEqual(point.longitude, longitude, places=4)

    def test_invalid_input(self):
        for miles, interval in (("100", 0), ("100", -5), ("0", 10)):
            with self.assertRaises(ValueError):
                self.distances(miles, interval)


class ETACalculatorTests(SimpleTestCase):
    def schedule(self, miles, speed=50, **rules):
        points = [
            RouteCheckpoint(number, Decimal(str(value)), 35.0, -100.0)
            for number, value in enumerate(miles, start=1)
        ]
        return ETACalculator().calculate(points, DEPARTURE, speed, driving_rules(**rules))

    def hours(self, schedule):
        return [
            (item.estimated_arrival - DEPARTURE).total_seconds() / 3600
            for item in schedule.checkpoints
        ]

    def kinds(self, schedule):
        return [stop.kind for stop in schedule.stops]

    def test_driving_time_is_distance_over_speed(self):
        self.assertEqual(self.hours(self.schedule([0, 50, 125])), [0, 1, 2.5])

    def test_break_starts_only_when_driving_continues(self):
        result = self.schedule([0, 400, 450])
        self.assertEqual(self.hours(result), [0, 8, 9.5])
        self.assertEqual(self.kinds(result), ["BREAK"])
        self.assertEqual(result.stops[0].distance_from_start_miles, 400)
        self.assertEqual(self.kinds(self.schedule([0, 400])), [])

    def test_daily_driving_limit(self):
        # 8 h + 0.5 h break + 3 h, then 10 h rest, then 1 h.
        result = self.schedule([0, 550, 600])
        self.assertEqual(self.hours(result), [0, 11.5, 22.5])
        self.assertEqual(self.kinds(result), ["BREAK", "DAILY_REST"])

    def test_on_duty_limit_includes_breaks(self):
        # 4 h, 1 h break, 4 h, 1 h break, then 1 h more reaches 11 h on duty.
        result = self.schedule(
            [0, 450, 500], breakinterval=4, breakduration=60, maxondutyhours=11
        )
        self.assertEqual(self.kinds(result), ["BREAK", "BREAK", "DAILY_REST"])
        self.assertEqual(self.hours(result), [0, 11, 22])

    def test_weekly_limit_requires_a_restart(self):
        # 20 h limit: 10 h, rest 10 h, 10 h, restart 34 h, 1 h.
        result = self.schedule(
            [0, 1050],
            breakinterval=24,
            maxdailydrivinghours=10,
            weeklydrivinglimit=20,
        )
        self.assertEqual(self.kinds(result), ["DAILY_REST", "RESTART"])
        self.assertEqual(self.hours(result)[-1], 10 + 10 + 10 + 34 + 1)

    def test_weekly_period_is_rolling(self):
        # 8 h in every 24 h is at most 16 h in 2 days, so 17 h is never reached.
        result = self.schedule(
            [0, 4000],
            breakinterval=24,
            maxdailydrivinghours=8,
            dailyrestduration=16,
            weeklydrivinglimit=17,
            weeklycycleperiod=2,
        )
        self.assertEqual(set(self.kinds(result)), {"DAILY_REST"})
        self.assertEqual(self.hours(result)[-1], 9 * 24 + 8)

    def test_changing_a_parameter_changes_the_result(self):
        self.assertEqual(self.hours(self.schedule([0, 450], breakduration=45))[-1], 9.75)
        self.assertEqual(self.hours(self.schedule([0, 450], breakduration=0))[-1], 9)

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            driving_rules(maxdailydrivinghours=0)
        with self.assertRaises(ValueError):
            driving_rules(restartduration=5)
        with self.assertRaises(ValueError):
            self.schedule([0, 10], speed=0)
        with self.assertRaises(ValueError):
            ETACalculator().calculate([], datetime(2027, 1, 1), 50, driving_rules())

    def test_result_does_not_depend_on_checkpoint_spacing(self):
        coarse = self.schedule([0, 3000], speed=57)
        fine = self.schedule([*range(0, 3000, 7), 3000], speed=57)
        self.assertEqual(coarse.stops, fine.stops)
        gap = abs(self.hours(coarse)[-1] - self.hours(fine)[-1])
        self.assertLess(gap, timedelta(seconds=1).total_seconds() / 3600)

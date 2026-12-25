from decimal import Decimal

from django.db import connections
from django.db.utils import ConnectionHandler
from django.test import SimpleTestCase

from engine.models import Risklevel
from engine.services.checkpoint.checkpoint_generator import CheckpointGenerator
from engine.services.recommendation.route_recommender import (
    RouteRecommender,
    measure_exposure,
)
from engine.services.risk.checkpoint_analyzer import CheckpointRiskResult

from .factories import DEPARTURE, LEVELS, SEVERE_SCORE, checkpoint, route


def recommender():
    """A recommender that needs no database."""
    return RouteRecommender(missing_forecast_score=SEVERE_SCORE)


class RouteRecommenderTests(SimpleTestCase):
    def evaluation(self, number, codes, hours=10, miles=100, **levels):
        """A route whose evenly spaced checkpoints have these risks. The first
        and last checkpoint cover half as many miles as the others."""
        step = Decimal(miles) / (len(codes) - 1)
        results = [
            CheckpointRiskResult(
                checkpoint=checkpoint(step * i, hours * i / (len(codes) - 1), i + 1),
                forecast=None,
                wind=LEVELS[code] if code == "NO_TRAVEL" else levels.get("wind"),
                rain=None,
                snow=None,
                load=None,
                final=LEVELS[code] if code else None,
            )
            for i, code in enumerate(codes)
        ]
        return recommender().evaluate(route(number=number), results, [], DEPARTURE)

    def winner(self, *evaluations):
        result = recommender().recommend(list(evaluations)).recommended
        return result and result.route.route_number

    def test_percentages_use_miles_nearest_to_each_checkpoint(self):
        item = self.evaluation(1, ["LOW", "HIGH", "LOW"])
        self.assertEqual(item.risk_percentages, {"LOW": 50, "HIGH": 50})
        self.assertEqual(item.worst_risk.code, "HIGH")
        self.assertEqual(item.estimated_travel_minutes, 600)

    def test_miles_and_average_keep_full_precision(self):
        exposure = self.evaluation(1, ["LOW", "HIGH", "SEVERE"], miles=101).exposure
        self.assertEqual(
            exposure.miles,
            {"LOW": Decimal("25.25"), "HIGH": Decimal("50.5"), "SEVERE": Decimal("25.25")},
        )
        self.assertEqual(exposure.average_risk, Decimal("1.75"))
        self.assertEqual(exposure.whole_miles("HIGH"), 51)
        self.assertEqual(exposure.whole_miles("MODERATE"), 0)

    def test_average_uses_the_scores_of_the_risk_levels(self):
        for code, score in (("LOW", 0), ("MODERATE", 1), ("HIGH", 2), ("SEVERE", 3)):
            exposure = self.evaluation(1, [code, code]).exposure
            self.assertEqual(exposure.average_risk, score, code)

    def test_fewest_severe_miles_win_even_with_more_high_miles(self):
        severe = self.evaluation(1, ["LOW", "SEVERE", "LOW"], hours=5)
        high = self.evaluation(2, ["HIGH", "HIGH", "HIGH"], hours=20)
        self.assertEqual(self.winner(severe, high), 2)

    def test_fifty_severe_miles_each_then_fewest_high_miles(self):
        """The acceptance test: 50 Severe miles each, 200 against 0 High miles.

        Route 1 is faster and has the lower route number, so only the High miles
        can put route 2 first.
        """
        with_high = self.evaluation(
            1, ["SEVERE", "HIGH", "HIGH", "LOW", "LOW"], hours=5, miles=400
        )
        without_high = self.evaluation(
            2, ["SEVERE", "LOW", "LOW", "LOW", "LOW"], hours=9, miles=400
        )
        for item, high_miles in ((with_high, 200), (without_high, 0)):
            self.assertEqual(item.exposure.whole_miles("SEVERE"), 50)
            self.assertEqual(item.exposure.whole_miles("HIGH"), high_miles)
        self.assertEqual(self.winner(with_high, without_high), 2)

    def test_high_miles_come_before_the_average(self):
        fewer_high = self.evaluation(1, ["HIGH", "MODERATE", "MODERATE"])  # 1.25
        lower_average = self.evaluation(2, ["LOW", "HIGH", "LOW"])  # 1.00
        self.assertEqual(self.winner(fewer_high, lower_average), 1)

    def test_miles_are_compared_as_whole_numbers(self):
        """50.0 and 50.2 Severe miles are equal, so the average decides."""
        fewer = self.evaluation(1, ["LOW", "SEVERE", "MODERATE"], miles=100)
        more = self.evaluation(2, ["LOW", "SEVERE", "LOW"], miles=Decimal("100.4"))
        self.assertEqual(self.winner(fewer, more), 2)

    def test_then_the_lowest_average_risk(self):
        moderate = self.evaluation(1, ["MODERATE", "MODERATE"], hours=5)
        low = self.evaluation(2, ["LOW", "MODERATE", "LOW"], hours=9)
        self.assertEqual(self.winner(moderate, low), 2)

    def test_then_the_shortest_travel_time(self):
        late = self.evaluation(1, ["LOW", "LOW", "LOW", "LOW"], hours=9)
        early = self.evaluation(2, ["LOW", "LOW"], hours=8)
        self.assertEqual(self.winner(late, early), 2)

    def test_then_the_first_route_number(self):
        first, second = (self.evaluation(number, ["LOW", "LOW"]) for number in (1, 2))
        self.assertEqual(self.winner(second, first), 1)

    def test_no_travel_is_excluded(self):
        blocked = self.evaluation(1, ["LOW", "NO_TRAVEL", "LOW"])
        severe = self.evaluation(2, ["SEVERE", "SEVERE"])
        self.assertEqual(blocked.exclusion_reason, "NO_TRAVEL")
        self.assertIsNone(blocked.exposure.average_risk)
        self.assertEqual(self.winner(blocked, severe), 2)
        self.assertIsNone(self.winner(blocked))

    def test_missing_forecast_is_excluded(self):
        unknown = self.evaluation(1, ["LOW", "LOW", None])
        self.assertEqual(unknown.exclusion_reason, "FORECAST_UNAVAILABLE")
        self.assertEqual(unknown.percentage_without_forecast, Decimal(25))
        self.assertIsNone(self.winner(unknown))

    def test_no_travel_counts_when_other_values_are_missing(self):
        item = self.evaluation(1, [None, "LOW"], wind=LEVELS["NO_TRAVEL"])
        self.assertEqual(item.exclusion_reason, "NO_TRAVEL")


class MissingForecastTests(SimpleTestCase):
    """Routes whose checkpoints are all Low, except the ones without a forecast."""

    def positions(self, miles, interval):
        checkpoints = CheckpointGenerator().generate(route(miles=miles), interval)
        return [item.distance_from_start_miles for item in checkpoints]

    def measure(self, miles, interval, missing_at):
        """missing_at: miles from the start of the checkpoints without a forecast."""
        positions = self.positions(miles, interval)
        missing = [Decimal(item) for item in missing_at]
        self.assertLessEqual(set(missing), set(positions))
        levels = [None if item in missing else LEVELS["LOW"] for item in positions]
        exposure = measure_exposure(positions, levels, SEVERE_SCORE)
        self.assertEqual(exposure.total_miles, Decimal(miles))
        return exposure

    def assert_missing(self, expected, *arguments):
        self.assertEqual(self.measure(*arguments).missing_miles(), Decimal(expected))

    def test_one_checkpoint_covers_half_of_the_road_on_each_side(self):
        for interval in (10, 25, 50):
            with self.subTest(interval):
                self.assert_missing(interval, "800", interval, ["400"])

    def test_adjacent_checkpoints_share_no_miles(self):
        self.assert_missing("50", "800", 25, ["400", "425"])
        self.assert_missing("75", "800", 25, ["400", "425", "450"])
        self.assert_missing("50", "800", 25, ["200", "600"])

    def test_the_first_and_last_checkpoint_cover_one_side(self):
        self.assert_missing("12.5", "800", 25, ["0"])
        self.assert_missing("12.5", "800", 25, ["800"])
        self.assert_missing("25", "800", 25, ["25"])

    def test_a_short_final_stretch(self):
        self.assert_missing("5", "810", 25, ["810"])
        self.assert_missing("17.5", "810", 25, ["800"])
        self.assert_missing("22.5", "810", 25, ["800", "810"])

    def test_everything_missing_is_the_whole_route(self):
        positions = self.positions("793.37", 25)
        exposure = measure_exposure(positions, [None] * len(positions), SEVERE_SCORE)
        self.assertEqual(exposure.missing_miles(), Decimal("793.37"))
        self.assertEqual(exposure.percentages(), {None: 100})

    def test_the_percentage_comes_from_the_unrounded_miles(self):
        exposure = self.measure("793", 25, ["793"])
        self.assertEqual(exposure.percentages()[None], Decimal("1.13"))  # 9 / 793

    def test_unrounded_and_saved_positions_give_the_same_result(self):
        """1277 km is 793.4910... miles, and the database saves 793.49."""
        positions = self.positions(str(Decimal(1277000) / Decimal("1609.344")), 25)
        saved = [item.quantize(Decimal("0.01")) for item in positions]
        self.assertNotEqual(positions, saved)
        levels = [None, *[LEVELS["HIGH"]] * (len(positions) - 2), None]
        self.assertEqual(
            measure_exposure(positions, levels, SEVERE_SCORE),
            measure_exposure(saved, levels, SEVERE_SCORE),
        )

    def test_segments_are_not_rounded_before_they_are_added(self):
        """Each checkpoint covers 0.005 miles that rounding would make 0.01."""
        positions = [Decimal(item) for item in ("0", "0.01", "0.02", "1")]
        exposure = measure_exposure(
            positions, [None, None, LEVELS["LOW"], LEVELS["LOW"]], SEVERE_SCORE
        )
        self.assertEqual(exposure.miles[None], Decimal("0.015"))


class MissingForecastRankingTests(SimpleTestCase):
    def evaluation(self, number, miles, codes, hours=10, wind=None):
        """codes: risk of the checkpoint at that mile. The others are Low."""
        points = CheckpointGenerator().generate(route(miles=miles), 25)
        results = [
            CheckpointRiskResult(
                checkpoint=checkpoint(
                    point.distance_from_start_miles, hours * i / (len(points) - 1), i + 1
                ),
                forecast=None,
                wind=wind,
                rain=None,
                snow=None,
                load=None,
                final=self.level(codes.get(int(point.distance_from_start_miles), "LOW")),
            )
            for i, point in enumerate(points)
        ]
        return recommender().evaluate(route(miles, number), results, [], DEPARTURE)

    @staticmethod
    def level(code):
        return LEVELS[code] if code else None

    def winner(self, *evaluations):
        result = recommender().recommend(list(evaluations)).recommended
        return result and result.route.route_number

    def test_the_limit_itself_is_allowed(self):
        cases = {"500": None, "499.99": "FORECAST_UNAVAILABLE", "500.01": None}
        for miles, reason in cases.items():  # 25 missing miles: 5%, a bit more, less
            with self.subTest(miles):
                item = self.evaluation(1, miles, {250: None})
                self.assertEqual(item.exposure.missing_miles(), 25)
                self.assertEqual(item.exclusion_reason, reason)

    def test_the_limit_is_a_setting(self):
        for limit, reason in ((Decimal("3.1"), "FORECAST_UNAVAILABLE"), (Decimal(4), None)):
            with self.settings(MAX_MISSING_FORECAST_PERCENT=limit):
                item = self.evaluation(1, "800", {400: None})  # 3.125%
                self.assertEqual(item.exclusion_reason, reason)

    def test_no_travel_excludes_even_with_little_missing(self):
        item = self.evaluation(1, "800", {400: None}, wind=LEVELS["NO_TRAVEL"])
        self.assertEqual(item.exclusion_reason, "NO_TRAVEL")

    def test_missing_miles_rank_as_severe_but_are_reported_apart(self):
        item = self.evaluation(1, "800", {400: None, 200: "SEVERE"})
        self.assertEqual(item.exposure.ranked_severe_miles(), 50)
        self.assertEqual(item.exposure.whole_miles("SEVERE"), 25)
        self.assertEqual(item.exposure.missing_miles(), 25)
        self.assertEqual(item.exposure.average_risk, Decimal(150) / 800)
        self.assertEqual(item.percentage_without_forecast, Decimal("3.13"))

    def test_a_gap_does_not_beat_fewer_severe_miles(self):
        severe = self.evaluation(1, "800", {800: "SEVERE"}, hours=20)  # 12.5 miles
        gap = self.evaluation(2, "800", {400: None}, hours=5)
        self.assertEqual(self.winner(severe, gap), 1)

    def test_a_gap_beats_more_severe_miles(self):
        severe = self.evaluation(1, "800", {200: "SEVERE", 400: "SEVERE"}, hours=5)
        gap = self.evaluation(2, "800", {400: None}, hours=20)
        self.assertEqual(self.winner(severe, gap), 2)

    def test_complete_weather_wins_when_the_risk_is_equal(self):
        gap = self.evaluation(1, "800", {400: None}, hours=5)
        severe = self.evaluation(2, "800", {400: "SEVERE"}, hours=20)
        self.assertEqual(gap.exposure.average_risk, severe.exposure.average_risk)
        self.assertEqual(self.winner(gap, severe), 2)

    def test_one_gap_no_longer_leaves_the_trip_without_a_recommendation(self):
        self.assertEqual(self.winner(self.evaluation(1, "800", {400: None})), 1)


class MissingForecastScoreTests(SimpleTestCase):
    """The score of the miles without a forecast is given or read, never fixed."""

    def average(self, service):
        """The average risk of a Low route with half of its forecast missing."""
        codes = ("LOW", None, "LOW")
        results = [
            CheckpointRiskResult(
                checkpoint=checkpoint(50 * i, i, i + 1),
                forecast=None,
                wind=None,
                rain=None,
                snow=None,
                load=None,
                final=LEVELS[code] if code else None,
            )
            for i, code in enumerate(codes)
        ]
        evaluation = service.evaluate(route(), results, [], DEPARTURE)
        return evaluation.exposure.average_risk

    def use_database(self, severe_score):
        """Send the queries to an SQLite database in memory, so that the real query
        runs without a test database on the project's server. It has its own name,
        because SimpleTestCase still forbids every use of the default database."""
        sqlite = {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}
        database = ConnectionHandler({"default": {}, "in_memory": sqlite})["in_memory"]
        original = connections["default"]
        connections["default"] = connections["in_memory"] = database
        self.addCleanup(database.close)
        self.addCleanup(connections.__delitem__, "in_memory")
        self.addCleanup(connections.__setitem__, "default", original)
        with database.schema_editor() as editor:
            editor.create_model(Risklevel)
        Risklevel.objects.create(code="HIGH", name="High", severityorder=3, score=2)
        return Risklevel.objects.create(
            code="SEVERE", name="Severe", severityorder=4, score=severe_score
        )

    def test_missing_miles_count_with_the_given_score(self):
        levels = [LEVELS["LOW"], None, LEVELS["LOW"]]
        positions = [Decimal(0), Decimal(50), Decimal(100)]
        for score in (0, 3, 7):
            with self.subTest(score):
                service = RouteRecommender(missing_forecast_score=score)
                self.assertEqual(self.average(service), Decimal(score) / 2)
                exposure = measure_exposure(positions, levels, score)
                self.assertEqual(exposure.average_risk, Decimal(score) / 2)

    def test_the_score_changes_only_the_average(self):
        levels = [LEVELS["LOW"], None, LEVELS["LOW"]]
        positions = [Decimal(0), Decimal(50), Decimal(100)]
        three, seven = (measure_exposure(positions, levels, score) for score in (3, 7))
        self.assertEqual(three.miles, seven.miles)
        self.assertEqual(three.ranked_severe_miles(), seven.ranked_severe_miles())

    def test_without_a_given_score_the_database_decides(self):
        """7 differs from the project's own data, so a fixed 3 would fail here."""
        severe = self.use_database(severe_score=7)
        service = RouteRecommender()
        self.assertEqual(service.missing_forecast_score, 7)
        self.assertEqual(self.average(service), Decimal("3.5"))

        severe.score = 5
        severe.save()
        self.assertEqual(RouteRecommender().missing_forecast_score, 5)

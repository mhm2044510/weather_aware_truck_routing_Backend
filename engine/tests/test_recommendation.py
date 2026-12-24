from decimal import Decimal

from django.test import SimpleTestCase

from engine.services.recommendation.route_recommender import RouteRecommender
from engine.services.risk.checkpoint_analyzer import CheckpointRiskResult

from .factories import DEPARTURE, LEVELS, checkpoint, route


class RouteRecommenderTests(SimpleTestCase):
    def evaluation(self, number, codes, hours=10, **levels):
        """A 100-mile route whose evenly spaced checkpoints have these risks."""
        step = 100 / (len(codes) - 1)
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
        return RouteRecommender().evaluate(route(number=number), results, [], DEPARTURE)

    def winner(self, *evaluations):
        result = RouteRecommender().recommend(list(evaluations)).recommended
        return result and result.route.route_number

    def test_percentages_use_miles_nearest_to_each_checkpoint(self):
        item = self.evaluation(1, ["LOW", "HIGH", "LOW"])
        self.assertEqual(item.risk_percentages, {"LOW": 50, "HIGH": 50})
        self.assertEqual(item.worst_risk.code, "HIGH")
        self.assertEqual(item.estimated_travel_minutes, 600)

    def test_lowest_worst_risk_wins_even_when_slower(self):
        fast = self.evaluation(1, ["LOW", "HIGH", "LOW"], hours=5)
        slow = self.evaluation(2, ["MODERATE", "MODERATE", "MODERATE"], hours=20)
        self.assertEqual(self.winner(fast, slow), 2)

    def test_then_the_smallest_share_at_that_risk(self):
        more = self.evaluation(1, ["LOW", "HIGH", "HIGH", "LOW", "LOW"], hours=5)
        less = self.evaluation(2, ["MODERATE", "HIGH", "LOW", "LOW", "LOW"], hours=9)
        self.assertEqual(self.winner(more, less), 2)

    def test_then_the_earliest_arrival(self):
        late = self.evaluation(1, ["LOW", "LOW", "LOW", "LOW"], hours=9)
        early = self.evaluation(2, ["LOW", "LOW"], hours=8)
        self.assertEqual(self.winner(late, early), 2)

    def test_no_travel_is_excluded(self):
        blocked = self.evaluation(1, ["LOW", "NO_TRAVEL", "LOW"])
        severe = self.evaluation(2, ["SEVERE", "SEVERE"])
        self.assertEqual(blocked.exclusion_reason, "NO_TRAVEL")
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

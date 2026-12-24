from decimal import Decimal
from unittest.mock import Mock

from django.test import SimpleTestCase

from engine.services.orchestration.trip_planner import TripPlanner, TripRequest
from engine.services.risk.load_evaluator import LoadEvaluator
from engine.services.risk.weather_classifier import WeatherClassifier

from .factories import (
    DEPARTURE,
    driving_rules,
    forecast,
    load_rules,
    location,
    route,
    weather_rules,
)


class TripPlannerTests(SimpleTestCase):
    def plan(self, winds, loadweight=20000):
        """Two 100-mile routes with checkpoints at 0, 50 and 100 miles."""
        self.weather = Mock()
        self.weather.get_forecasts.return_value = [
            forecast(wind=wind) if wind else None for wind in winds
        ]
        geonames = Mock()
        geonames.find_city.side_effect = [location("Dallas"), location("Waco")]
        routes = Mock()
        routes.get_routes.return_value = [route(number=1), route(number=2)]
        planner = TripPlanner(
            geonames_service=geonames,
            route_service=routes,
            weather_service=self.weather,
            weather_classifier=WeatherClassifier(weather_rules()),
            load_evaluator=LoadEvaluator(load_rules()),
        )
        return planner.plan(
            TripRequest(
                origin_city="Dallas",
                origin_state="TX",
                destination_city="Waco",
                destination_state="TX",
                departuredatetime=DEPARTURE,
                loadweight=Decimal(loadweight),
                drivingspeed=Decimal(50),
                checkpoint_distance_miles=Decimal(50),
                rules=driving_rules(),
            )
        )

    def test_routes_share_one_weather_request_and_keep_their_forecasts(self):
        plan = self.plan(["5", "36", "5", "5", "26", "5"])
        self.assertEqual(self.weather.get_forecasts.call_count, 1)
        self.assertEqual(len(self.weather.get_forecasts.call_args.args[0]), 6)
        self.assertEqual(
            [item.worst_risk.code for item in plan.evaluations], ["HIGH", "MODERATE"]
        )
        self.assertEqual(plan.recommended.route.route_number, 2)
        self.assertEqual((plan.origin.name, plan.destination.name), ("Dallas", "Waco"))
        self.assertEqual(plan.recommended.estimated_travel_minutes, 120)

    def test_heavy_load_raises_the_final_risk(self):
        plan = self.plan(["5", "36", "5", "5", "36", "5"], loadweight=45000)
        middle = plan.evaluations[0].checkpoints[1]
        self.assertEqual((middle.wind.code, middle.load.code), ("HIGH", "SEVERE"))
        self.assertEqual(middle.final.code, "SEVERE")

    def test_no_route_can_be_recommended(self):
        plan = self.plan(["5", "60", "5", "5", "5", None])
        self.assertIsNone(plan.recommended)
        self.assertEqual(
            [item.exclusion_reason for item in plan.evaluations],
            ["NO_TRAVEL", "FORECAST_UNAVAILABLE"],
        )

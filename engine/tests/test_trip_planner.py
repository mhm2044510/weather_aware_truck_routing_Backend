from decimal import Decimal
from unittest.mock import Mock

from django.test import SimpleTestCase

from engine.services.external.open_meteo.service import CheckpointForecasts
from engine.services.orchestration.trip_planner import TripPlanner, TripRequest
from engine.services.recommendation.route_recommender import RouteRecommender
from engine.services.risk.load_evaluator import LoadEvaluator
from engine.services.risk.weather_classifier import WeatherClassifier
from engine.services.route.service import RouteOptions

from .factories import (
    DEPARTURE,
    SEVERE_SCORE,
    driving_rules,
    forecast,
    load_rules,
    location,
    route,
    weather_rules,
)


class TripPlannerTests(SimpleTestCase):
    def plan(self, winds, loadweight=20000, hourly_wind="5"):
        """Two 100-mile routes with checkpoints at 0, 50 and 100 miles."""
        self.weather = Mock()
        self.weather.get_trip_forecasts.return_value = [
            CheckpointForecasts(
                arrival=forecast(wind=wind) if wind else None,
                hourly=[forecast(wind=hourly_wind)] * 49,
            )
            for wind in winds
        ]
        geonames = Mock()
        geonames.find_city.side_effect = [location("Dallas"), location("Waco")]
        routes = Mock()
        routes.find_routes.return_value = RouteOptions(
            routes=[route(number=1), route(number=2)], rejections={"SLOW": 4}
        )
        planner = TripPlanner(
            geonames_service=geonames,
            route_service=routes,
            weather_service=self.weather,
            weather_classifier=WeatherClassifier(weather_rules()),
            load_evaluator=LoadEvaluator(load_rules()),
            route_recommender=RouteRecommender(missing_forecast_score=SEVERE_SCORE),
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
        self.assertEqual(self.weather.get_trip_forecasts.call_count, 1)
        checkpoints, departure = self.weather.get_trip_forecasts.call_args.args
        self.assertEqual((len(checkpoints), departure), (6, DEPARTURE))
        self.assertEqual(
            [item.worst_risk.code for item in plan.evaluations], ["HIGH", "MODERATE"]
        )
        self.assertEqual(plan.recommended.route.route_number, 2)
        self.assertEqual((plan.origin.name, plan.destination.name), ("Dallas", "Waco"))
        self.assertEqual(plan.recommended.estimated_travel_minutes, 120)
        self.assertEqual(plan.route_rejections, {"SLOW": 4})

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

    def test_hourly_weather_never_changes_the_risk_or_the_ranking(self):
        """60 mph at every other hour would be NO_TRAVEL if it counted."""
        winds = ["5", "36", "5", "5", "26", "5"]
        calm, storm = self.plan(winds), self.plan(winds, hourly_wind="60")
        for plan in (calm, storm):
            self.assertEqual(plan.recommended.route.route_number, 2)
            self.assertEqual(
                [item.exclusion_reason for item in plan.evaluations], [None] * 2
            )
        self.assertEqual(calm.recommended.exposure, storm.recommended.exposure)
        self.assertEqual(len(storm.recommended.checkpoints[0].hourly), 49)

    def test_a_missing_arrival_forecast_stays_missing_when_other_hours_exist(self):
        plan = self.plan(["5", None, "5", "5", "5", "5"])
        middle = plan.evaluations[0].checkpoints[1]
        self.assertIsNone(middle.final)
        self.assertEqual(len(middle.hourly), 49)
        self.assertEqual(plan.evaluations[0].exposure.missing_miles(), 50)

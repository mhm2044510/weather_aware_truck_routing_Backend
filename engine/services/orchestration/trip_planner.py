"""Trip planner: coordinates the trip planning workflow.

Workflow, with each step delegated to its responsible service:
 1. Receive trip input.
 2. Resolve source and destination through GeoNames.
 3. Request route alternatives through OSRM.
 4. Generate checkpoints for each route using checkpoint_distance_miles.
 5. Calculate the ETA for each checkpoint.
 6. Collect checkpoint coordinates.
 7. Request forecasts through Open-Meteo (multi-location where possible).
 8. Associate forecasts with checkpoints and ETAs.
 9. Classify weather risks.
10. Evaluate truck load.
11. Analyze checkpoint risks.
12. Evaluate routes.
13. Select the recommended route using the predefined rules.
14. Return the result.

Must not contain calculations or classification formulas. Keep each step in a
small, clearly named method.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from ..checkpoint.checkpoint_generator import CheckpointGenerator
from ..checkpoint.eta_calculator import DrivingRules, ETACalculator
from ..external.geonames.service import GeoNamesService, Location
from ..external.open_meteo.service import OpenMeteoService
from ..recommendation.route_recommender import RouteEvaluation, RouteRecommender
from ..risk.checkpoint_analyzer import CheckpointAnalyzer
from ..risk.load_evaluator import LoadEvaluator
from ..risk.weather_classifier import WeatherClassifier
from ..route.service import RouteService


@dataclass(frozen=True)
class TripRequest:
    origin_city: str
    origin_state: str  # two-letter code
    destination_city: str
    destination_state: str  # two-letter code
    departuredatetime: datetime  # with time zone
    loadweight: Decimal  # pounds
    drivingspeed: Decimal  # MPH
    checkpoint_distance_miles: Decimal
    rules: DrivingRules


@dataclass(frozen=True)
class TripPlan:
    origin: Location
    destination: Location
    recommended: RouteEvaluation | None  # None when no route can be recommended
    evaluations: list[RouteEvaluation]
    # Reason -> number of rejected routes. Explains a trip with fewer routes than the
    # maximum, and is empty otherwise.
    route_rejections: dict[str, int]


class TripPlanner:
    def __init__(
        self,
        geonames_service=None,
        route_service=None,
        checkpoint_generator=None,
        eta_calculator=None,
        weather_service=None,
        weather_classifier=None,
        load_evaluator=None,
        checkpoint_analyzer=None,
        route_recommender=None,
    ):
        self.geonames_service = geonames_service or GeoNamesService()
        self.route_service = route_service or RouteService()
        self.checkpoint_generator = checkpoint_generator or CheckpointGenerator()
        self.eta_calculator = eta_calculator or ETACalculator()
        self.weather_service = weather_service or OpenMeteoService()
        self.weather_classifier = weather_classifier or WeatherClassifier()
        self.load_evaluator = load_evaluator or LoadEvaluator()
        self.checkpoint_analyzer = checkpoint_analyzer or CheckpointAnalyzer()
        self.route_recommender = route_recommender or RouteRecommender()

    def plan(self, request):
        """Run the complete trip planning workflow."""
        origin, destination = self._resolve_locations(request)
        options = self.route_service.find_routes(origin, destination)
        routes = options.routes
        schedules = [self._schedule(route, request) for route in routes]
        forecasts = self._get_forecasts(schedules, request.departuredatetime)
        evaluations = [
            self._evaluate_route(route, schedule, route_forecasts, request)
            for route, schedule, route_forecasts in zip(routes, schedules, forecasts)
        ]
        result = self.route_recommender.recommend(evaluations)
        return TripPlan(
            origin=origin,
            destination=destination,
            recommended=result.recommended,
            evaluations=result.evaluations,
            route_rejections=options.rejections,
        )

    def _resolve_locations(self, request):
        find_city = self.geonames_service.find_city
        return (
            find_city(request.origin_city, request.origin_state),
            find_city(request.destination_city, request.destination_state),
        )

    def _schedule(self, route, request):
        checkpoints = self.checkpoint_generator.generate(
            route, request.checkpoint_distance_miles
        )
        return self.eta_calculator.calculate(
            checkpoints, request.departuredatetime, request.drivingspeed, request.rules
        )

    def _get_forecasts(self, schedules, departuredatetime):
        """Request the weather of all routes together, then split it by route."""
        checkpoints = [item for schedule in schedules for item in schedule.checkpoints]
        forecasts = iter(
            self.weather_service.get_trip_forecasts(checkpoints, departuredatetime)
        )
        return [[next(forecasts) for _ in item.checkpoints] for item in schedules]

    def _evaluate_route(self, route, schedule, forecasts, request):
        results = [
            self._analyze_checkpoint(checkpoint, item, request.loadweight)
            for checkpoint, item in zip(schedule.checkpoints, forecasts)
        ]
        return self.route_recommender.evaluate(
            route, results, schedule.stops, request.departuredatetime
        )

    def _analyze_checkpoint(self, checkpoint, forecasts, loadweight):
        forecast = forecasts.arrival
        weather_risk = self.weather_classifier.classify(forecast)
        wind_speed = forecast.wind_speed_mph if forecast else None
        load_risk = self.load_evaluator.evaluate(loadweight, wind_speed)
        return self.checkpoint_analyzer.analyze(
            checkpoint, forecast, weather_risk, load_risk, forecasts.hourly
        )

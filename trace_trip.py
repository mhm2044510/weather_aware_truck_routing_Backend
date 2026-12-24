"""Run one trip step by step and print what each Engine service returns.

Usage, from the project folder:  python trace_trip.py
It makes the same calls as TripPlanner.plan(), in the same order. It uses Neon
and the three providers, and saves nothing. Change the values below freely.
"""

import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from engine.services.checkpoint.eta_calculator import DrivingRules  # noqa: E402
from engine.services.orchestration.trip_planner import TripPlanner  # noqa: E402
ORIGIN = ("Boston", "MA")
DESTINATION = ("Atlanta", "GA")
DEPARTURE = datetime.now(timezone.utc) + timedelta(hours=2)
LOAD_POUNDS = Decimal(42000)
SPEED_MPH = Decimal(55)
CHECKPOINT_MILES = Decimal(100)
RULES = DrivingRules(
    breakinterval=Decimal(8),
    breakduration=Decimal(30),
    maxdailydrivinghours=Decimal(11),
    dailyrestduration=Decimal(10),
    maxondutyhours=Decimal(14),
    weeklydrivinglimit=Decimal(70),
    weeklycycleperiod=Decimal(8),
    restartduration=Decimal(34),
)


def code(level):
    return level.code if level else "-"


def main():
    planner = TripPlanner()

    print("STEP 1  Cities (GeoNames)")
    origin = planner.geonames_service.find_city(*ORIGIN)
    destination = planner.geonames_service.find_city(*DESTINATION)
    for place in (origin, destination):
        print(f"  {place.name}, {place.state_code}: {place.latitude}, {place.longitude}")

    print("STEP 2  Routes (OSRM)")
    routes = planner.route_service.get_routes(origin, destination)
    for route in routes:
        print(f"  Route {route.route_number}: {route.distance_miles:.1f} miles")
        print("  Geometry:")
        print(route.geometry.keys())
    print("STEP 3  Checkpoints and ETAs")

    schedules = []

    for route in routes:
      points = planner.checkpoint_generator.generate(route, CHECKPOINT_MILES)

    schedule = planner.eta_calculator.calculate(
        points, DEPARTURE, SPEED_MPH, RULES
    )

    schedules.append(schedule)

    print(f"Route {route.route_number}: {len(points)} checkpoints")

    print("STEP 4  Forecasts (Open-Meteo), one request for all routes")
    everything = [item for schedule in schedules for item in schedule.checkpoints]
    forecasts_data = planner.weather_service.get_forecasts(everything)
    
    print(f"Total forecasts: {len(forecasts_data)}")

    for i, forecast in enumerate(forecasts_data, start=1):
       print(f"\nForecast #{i}")
       print(forecast)

    forecasts = iter(forecasts_data)
    print("STEP 5  Checkpoints and Checkpoint Risks")

    evaluations = []

    for route, schedule in zip(routes, schedules):

      print(f"\n========== ROUTE {route.route_number} ==========")

    results = []

    for sequence, point in enumerate(schedule.checkpoints, start=1):

        forecast = next(forecasts)

        weather = planner.weather_classifier.classify(forecast)

        wind = forecast.wind_speed_mph if forecast else None

        load = planner.load_evaluator.evaluate(LOAD_POUNDS, wind)

        result = planner.checkpoint_analyzer.analyze(
            point, forecast, weather, load
        )

        results.append(result)

        # Checkpoint data
        print(f"\nCheckpoint #{sequence}")

        print("  [Checkpoint]")
        print(f"  Route Number: {route.route_number}")
        print(f"  Sequence Number: {sequence}")
        print(f"  Distance From Start: {point.distance_from_start_miles}")
        print(f"  Latitude: {point.latitude}")
        print(f"  Longitude: {point.longitude}")
        print(f"  Estimated Arrival: {point.estimated_arrival}")

        # CheckpointRisk data
        print("  [CheckpointRisk]")
        print(f"  Wind Risk Level: {code(result.wind)}")
        print(f"  Rain Risk Level: {code(result.rain)}")
        print(f"  Snow Risk Level: {code(result.snow)}")
        print(f"  Final Risk Level: {code(result.final)}")

        print(f"  Forecast Available: {'Yes' if forecast else 'No'}")

    evaluations.append(
        planner.route_recommender.evaluate(
            route, results, schedule.stops, DEPARTURE
        )
    )

    print("STEP 6  Route evaluation and recommendation")

    for item in evaluations:
       print("\nRoute Evaluation:")
       print(item)

       print("\nRisk Percentages:")
       print(item.risk_percentages)

       print("\nEstimated Travel Time:")
       print(item.estimated_travel_minutes)
       best = planner.route_recommender.recommend(evaluations).recommended
       print("  RECOMMENDED:", f"route {best.route.route_number}" if best else "none")


def print_checkpoint(result):
    point, forecast = result.checkpoint, result.forecast
    start = f"    {point.distance_from_start_miles:4.0f}  {point.estimated_arrival:%d %b %H:%M}"
    if forecast is None:
        print(f"{start}  no forecast")
        return
    values = (forecast.wind_speed_mph, forecast.rain_in_per_hour, forecast.snow_in_per_hour)
    wind, rain, snow = ("?" if value is None else value for value in values)
    levels = "/".join(code(x) for x in (result.wind, result.rain, result.snow, result.load))
    print(f"{start}  {wind!s:>4}  {rain!s:<5}  {snow!s:<5}  {levels} -> {code(result.final)}")


if __name__ == "__main__":
    main()

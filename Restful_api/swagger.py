"""Descriptions of the endpoints for the Swagger page at /api/docs/."""

from datetime import timedelta

from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema

from .Data.Requests.city_search_request import CitySearchRequest
from .Data.Requests.plan_trip_request import PlanTripRequest
from .Data.Requests.trip_list_request import TripListRequest


def _result(description):
    return OpenApiResponse(OpenApiTypes.OBJECT, description=description)


INVALID = _result("The input is not valid.")
NOT_FOUND = _result("The trip does not exist.")
PROVIDER_ERROR = _result("GeoNames, OSRM or Open-Meteo failed.")

EXAMPLE_TRIP = {
    "origin": {"city": "Dallas", "stateCode": "TX"},
    "destination": {"city": "Denver", "stateCode": "CO"},
    # One day after the server starts, so that a forecast exists.
    "departureDateTime": f"{timezone.now() + timedelta(days=1):%Y-%m-%dT%H:00:00Z}",
    "loadWeight": 18000,
    "drivingSpeed": 65,
    "checkpointIntervalMiles": 50,
    "drivingRules": {
        "breakInterval": 8,
        "breakDurationMinutes": 30,
        "maxDailyDrivingHours": 11,
        "dailyRestDuration": 10,
        "maxOnDutyHours": 14,
        "weeklyDrivingLimit": 70,
        "weeklyDrivingPeriodDays": 8,
        "restartDuration": 34,
    },
}

states_docs = extend_schema(
    tags=["Locations"],
    summary="List the US states",
    responses={200: _result("The states.")},
)
cities_docs = extend_schema(
    tags=["Locations"],
    summary="Search the cities of a state",
    parameters=[CitySearchRequest],
    responses={
        200: _result("The matching cities."),
        400: INVALID,
        502: PROVIDER_ERROR,
    },
)
plan_docs = extend_schema(
    tags=["Trips"],
    summary="Plan a trip and save it",
    description="Weights are in pounds, speed in MPH. Returns only the trip ID.",
    request=PlanTripRequest,
    examples=[OpenApiExample("Dallas to Denver", EXAMPLE_TRIP, request_only=True)],
    responses={
        201: _result("The ID of the saved trip."),
        400: INVALID,
        502: PROVIDER_ERROR,
    },
)
trip_list_docs = extend_schema(
    tags=["Trips"],
    operation_id="trips_list",
    summary="List the saved trips, newest first",
    parameters=[TripListRequest],
    responses={200: _result("One page of trips."), 400: INVALID},
)
trip_details_docs = extend_schema(
    tags=["Trips"],
    summary="Get the saved input of a trip",
    responses={200: _result("The trip."), 404: NOT_FOUND},
)
routes_docs = extend_schema(
    tags=["Trips"],
    summary="Get the routes of a trip",
    responses={200: _result("The routes and the recommended one."), 404: NOT_FOUND},
)
checkpoints_docs = extend_schema(
    tags=["Trips"],
    summary="Get the checkpoints of a trip, grouped by route",
    responses={200: _result("Checkpoints with weather and risk."), 404: NOT_FOUND},
)
weather_docs = extend_schema(
    tags=["Trips"],
    summary="Get the hourly weather of a trip",
    description=(
        "The forecasts from hour 0 to 48 after the departure at every checkpoint, as "
        "one list per value. null means that the forecast is missing."
    ),
    responses={200: _result("Hourly weather by checkpoint."), 404: NOT_FOUND},
)

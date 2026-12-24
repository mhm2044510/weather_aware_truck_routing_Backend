"""API tests. They use neither the database nor the internet."""

import logging
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from engine.models import Unitofmeasurement
from engine.services.external.geonames.service import LocationNotFoundError
from engine.services.external.http import ExternalServiceError
from engine.tests.factories import location

from .Data.Responses.cities_response import CitiesResponse, CityItem
from .Data.Responses.plan_trip_response import PlanTripResponse
from .Data.Responses.trips_response import TripListResponse
from .Services.errors import InvalidTripError, MissingLookupError, TripNotFoundError
from .Services.location_service import LocationService
from .Services.route_service import TripRoutesService
from .Services.trip_planning_service import TripPlanningService
from .Services.trip_reading_service import TripReadingService
from .Services.trip_storage_service import TripStorageService

SEARCH_CITIES = "Restful_api.Endpoints.locations.LocationService"
PLANNING = "Restful_api.Endpoints.trips.TripPlanningService"


def plan_body(**changes):
    return {
        "origin": {"city": "Dallas", "stateCode": "TX"},
        "destination": {"city": "Denver", "stateCode": "CO"},
        "departureDateTime": "2026-12-25T08:00:00Z",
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
    } | changes


class LocationEndpointTests(SimpleTestCase):
    def test_states(self):
        with patch("Restful_api.Services.location_service.GeoNamesService"):
            response = self.client.get("/api/locations/states/")
        states = response.json()["states"]
        self.assertEqual(len(states), 51)
        self.assertIn({"code": "TX", "name": "Texas"}, states)

    def test_cities(self):
        with patch(SEARCH_CITIES) as service:
            service.return_value.search_cities.return_value = CitiesResponse(
                cities=[CityItem("Dallas", "TX", 32.78, -96.8)]
            )
            response = self.client.get("/api/locations/cities/?state=tx&search=Dal")
        service.return_value.search_cities.assert_called_once_with(state="TX", search="Dal")
        self.assertEqual(
            response.json(),
            {
                "cities": [
                    {
                        "name": "Dallas",
                        "stateCode": "TX",
                        "latitude": 32.78,
                        "longitude": -96.8,
                    }
                ]
            },
        )

    def test_invalid_search(self):
        for query in ("", "?state=TX", "?state=XX&search=Dal", "?state=TX&search="):
            response = self.client.get(f"/api/locations/cities/{query}")
            self.assertEqual(response.status_code, 400, query)
            self.assertEqual(response.json()["error"]["code"], "VALIDATION_ERROR")

    def test_service_uses_the_engine_integration(self):
        geonames = Mock()
        geonames.search_cities.return_value = [location("Dallas")]
        result = LocationService(geonames).search_cities("TX", "Dal")
        geonames.search_cities.assert_called_once_with("Dal", "TX")
        self.assertEqual(result.cities[0].name, "Dallas")


class PlanTripEndpointTests(SimpleTestCase):
    def post(self, body):
        return self.client.post("/api/trips/plan/", body, content_type="application/json")

    def test_returns_only_the_trip_id(self):
        with patch(PLANNING) as service:
            service.return_value.plan_trip.return_value = PlanTripResponse(tripId=125)
            response = self.post(plan_body())
        self.assertEqual((response.status_code, response.json()), (201, {"tripId": 125}))

    def test_invalid_fields_are_named(self):
        rules = plan_body()["drivingRules"]
        del rules["breakDurationMinutes"]
        body = plan_body(
            origin={"city": "Dallas", "stateCode": "ZZ"}, loadWeight=0, drivingRules=rules
        )
        error = self.post(body).json()["error"]
        self.assertEqual(set(error["fields"]), {"origin", "loadWeight", "drivingRules"})
        self.assertIn("breakDurationMinutes", error["fields"]["drivingRules"])

    def test_malformed_json(self):
        response = self.post("{not json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "PARSE_ERROR")

    def test_wrong_method(self):
        response = self.client.get("/api/trips/plan/")
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.json()["error"]["code"], "METHOD_NOT_ALLOWED")

    def test_errors_become_responses(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        cases = (
            (InvalidTripError("x"), 400, "INVALID_TRIP"),
            (LocationNotFoundError("x"), 400, "CITY_NOT_FOUND"),
            (ExternalServiceError("x"), 502, "PROVIDER_ERROR"),
            (MissingLookupError("x"), 500, "CONFIGURATION_ERROR"),
        )
        for error, http_status, code in cases:
            with patch(PLANNING) as service, self.subTest(code):
                service.return_value.plan_trip.side_effect = error
                response = self.post(plan_body())
                self.assertEqual(response.status_code, http_status)
                self.assertEqual(response.json()["error"], {"code": code, "message": "x"})


class TripReadingEndpointTests(SimpleTestCase):
    def test_unknown_trip(self):
        cases = {
            "routes": "Restful_api.Endpoints.routes.TripRoutesService.get_routes",
            "checkpoints": (
                "Restful_api.Endpoints.checkpoints.TripCheckpointsService.get_checkpoints"
            ),
        }
        for name, method in cases.items():
            with patch(method, side_effect=TripNotFoundError("Trip 9 does not exist.")):
                response = self.client.get(f"/api/trips/9/{name}/")
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.json()["error"]["code"], "TRIP_NOT_FOUND")


class TripPlanningServiceTests(SimpleTestCase):
    def data(self, **rules):
        body = plan_body()
        body["drivingRules"] = {
            key: Decimal(value) for key, value in (body["drivingRules"] | rules).items()
        }
        return body

    def test_input_reaches_the_engine_and_the_result_is_saved(self):
        planner, storage = Mock(), Mock()
        storage.save.return_value = 7
        result = TripPlanningService(planner, storage).plan_trip(self.data())
        request = planner.plan.call_args.args[0]
        self.assertEqual((request.origin_city, request.destination_state), ("Dallas", "CO"))
        self.assertEqual(request.checkpoint_distance_miles, 50)
        self.assertEqual(request.rules.breakduration, 30)
        self.assertEqual(request.rules.weeklycycleperiod, 8)
        storage.save.assert_called_once_with(
            request, planner.plan.return_value, storage.load_units.return_value
        )
        self.assertEqual(result.tripId, 7)

    def test_rules_rejected_by_the_engine(self):
        planner, storage = Mock(), Mock()
        with self.assertRaisesRegex(InvalidTripError, "restartduration"):
            TripPlanningService(planner, storage).plan_trip(self.data(restartDuration=5))
        planner.plan.assert_not_called()
        storage.save.assert_not_called()

    def test_missing_unit_stops_before_the_engine_runs(self):
        planner = Mock()
        records = [Unitofmeasurement(code=code) for code in ("MPH", "LB", "IN/HR")]
        with patch.object(Unitofmeasurement.objects, "filter", return_value=records):
            with self.assertRaisesRegex(MissingLookupError, "MILE"):
                TripPlanningService(planner, TripStorageService()).plan_trip(self.data())
        planner.plan.assert_not_called()


class TripListAndDetailsTests(SimpleTestCase):
    SERVICE = "Restful_api.Endpoints.trips.TripReadingService"

    def test_list_uses_the_requested_page(self):
        empty = TripListResponse(page=2, pageSize=5, totalCount=0, trips=[])
        with patch(self.SERVICE) as service:
            service.return_value.list_trips.return_value = empty
            response = self.client.get("/api/trips/?page=2&pageSize=5")
        service.return_value.list_trips.assert_called_once_with(page=2, page_size=5)
        self.assertEqual(
            response.json(), {"page": 2, "pageSize": 5, "totalCount": 0, "trips": []}
        )

    def test_list_rejects_invalid_pages(self):
        for query in ("page=0", "page=x", "pageSize=101"):
            response = self.client.get(f"/api/trips/?{query}")
            self.assertEqual(response.status_code, 400, query)

    def test_unknown_trip(self):
        with patch(self.SERVICE) as service:
            service.return_value.get_trip.side_effect = TripNotFoundError("x")
            response = self.client.get("/api/trips/9/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "TRIP_NOT_FOUND")

    def test_item(self):
        moment = datetime(2026, 12, 25, 11, tzinfo=timezone.utc)
        item = TripReadingService._to_item(
            SimpleNamespace(
                tripid=7,
                origin="Dallas, TX",
                destination="Denver, CO",
                departuredatetime=moment,
                loadweight=Decimal("18000.00"),
                loadunitid=Mock(symbol="lb"),
                drivingspeed=Decimal(65),
                drivingspeedunitid=Mock(symbol="mph"),
                samplinginterval=Decimal(50),
                samplingunitid=Mock(symbol="mi"),
                breakinterval=Decimal(8),
                breakduration=30,
                maxdailydrivinghours=Decimal(11),
                createdat=moment,
                recommendedrouteid_id=None,
            )
        )
        self.assertEqual((item.loadWeight, item.loadUnit), (18000.0, "lb"))
        self.assertIsNone(item.recommendedRouteId)


class RouteExclusionTests(SimpleTestCase):
    def reason(self, no_travel, missing):
        return TripRoutesService._exclusion_reason(
            SimpleNamespace(has_no_travel=no_travel, has_missing_risk=missing)
        )

    def test_reason(self):
        self.assertEqual(self.reason(True, True), "NO_TRAVEL")
        self.assertEqual(self.reason(False, True), "FORECAST_UNAVAILABLE")
        self.assertIsNone(self.reason(False, False))

    def test_share_without_forecast(self):
        summary = SimpleNamespace(
            notravelpercentage=Decimal(0),
            severepercentage=Decimal(0),
            highpercentage=Decimal("33.33"),
            moderatepercentage=Decimal("33.33"),
            lowpercentage=Decimal("33.33"),
        )
        share = TripRoutesService._to_summary
        self.assertEqual(share(summary, False).percentageWithoutForecast, 0)
        self.assertEqual(share(summary, True).percentageWithoutForecast, 0.01)


class CorsTests(SimpleTestCase):
    def preflight(self, origin):
        return self.client.options(
            "/api/trips/plan/",
            headers={"origin": origin, "access-control-request-method": "POST"},
        )

    def test_only_the_frontend_is_allowed(self):
        allow = "Access-Control-Allow-Origin"
        with self.settings(CORS_ALLOWED_ORIGINS=["http://localhost:5173"]):
            allowed = self.preflight("http://localhost:5173")
            refused = self.preflight("http://evil.example")
        self.assertEqual(allowed.headers[allow], "http://localhost:5173")
        self.assertNotIn(allow, refused.headers)

"""API tests. They use neither the database nor the internet."""

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from engine.models import Unitofmeasurement
from engine.services.external.geonames.service import LocationNotFoundError
from engine.services.external.http import ExternalServiceError
from engine.tests.factories import DEPARTURE, LEVELS, SEVERE_SCORE, location

from .Data.Responses.cities_response import CitiesResponse, CityItem
from .Data.Responses.plan_trip_response import PlanTripResponse
from .Data.Responses.trips_response import TripListResponse
from .Services.errors import InvalidTripError, MissingLookupError, TripNotFoundError
from .Services.location_service import LocationService
from .Services.route_note import read_route_note, write_route_note
from .Services.route_service import TripRoutesService
from .Services.trip_planning_service import TripPlanningService
from .Services.trip_reading_service import TripReadingService
from .Services.trip_storage_service import TripStorageService
from .Services.trip_weather_service import TripWeatherService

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


class SavedRouteTests(SimpleTestCase):
    """Routes read from the database. Saved checkpoints are 25 miles apart."""

    SINCE = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)

    def route(self, *codes, has_no_travel=False):
        """codes: final risk of each checkpoint. None has no saved risk."""
        checkpoints = [
            SimpleNamespace(
                distancefromstart=Decimal(25 * index),
                **({"checkpointrisk": Mock(finalrisklevelid=LEVELS[code])} if code else {}),
            )
            for index, code in enumerate(codes)
        ]
        return SimpleNamespace(
            routeid=5,
            routenumber=1,
            distance=checkpoints[-1].distancefromstart,
            distanceunitid=Mock(symbol="mi"),
            geometry={},
            has_no_travel=has_no_travel,
            checkpoint_set=Mock(all=Mock(return_value=checkpoints)),
            routerisksummary=SimpleNamespace(
                estimatedtraveltimeminutes=600,
                notravelpercentage=Decimal(0),
                severepercentage=Decimal(0),
                highpercentage=Decimal(0),
                moderatepercentage=Decimal(0),
                lowpercentage=Decimal("96.88"),
            ),
        )

    def item(self, route, max_missing=5, recommended_id=5, severe_score=SEVERE_SCORE):
        return TripRoutesService()._to_item(
            route, recommended_id, Decimal(max_missing), severe_score
        )

    def test_saved_checkpoints_give_the_miles_the_engine_ranked(self):
        item = self.item(self.route("SEVERE", "HIGH", "LOW"))
        miles = item.riskMiles
        self.assertEqual((miles.severe, miles.high, miles.low), (13, 25, 13))
        self.assertEqual((miles.noTravel, miles.moderate, miles.withoutForecast), (0, 0, 0))
        self.assertEqual(item.averageRisk, 1.75)

    def test_missing_miles_and_percentage(self):
        """32 stretches of 25 miles. The last checkpoint covers only 12.5 of them."""
        item = self.item(self.route(*["LOW"] * 32, None))
        self.assertEqual(item.riskMiles.withoutForecast, 12.5)
        self.assertEqual(item.riskMiles.severe, 0)
        self.assertEqual(item.rankedSevereMiles, 13)
        self.assertEqual(item.riskSummary.percentageWithoutForecast, 1.56)
        self.assertIsNone(item.exclusionReason)

    def test_missing_miles_count_with_the_current_severe_score(self):
        route = self.route("LOW", None, "LOW")  # half of the miles are missing
        for score in (SEVERE_SCORE, 7):
            self.assertEqual(self.item(route, severe_score=score).averageRisk, score / 2)

    def test_missing_share_above_the_limit(self):
        codes = ["LOW"] * 33
        codes[10] = codes[11] = None  # 50 of 800 miles, 6.25%
        item = self.item(self.route(*codes))
        self.assertEqual(item.riskSummary.percentageWithoutForecast, 6.25)
        self.assertEqual(item.exclusionReason, "FORECAST_UNAVAILABLE")

    def test_no_travel_comes_first(self):
        item = self.item(self.route("LOW", None, has_no_travel=True))
        self.assertEqual(item.exclusionReason, "NO_TRAVEL")

    def test_previous_rules_allow_no_missing_forecast(self):
        limit = TripRoutesService._max_missing_percentage("PREVIOUS")
        gap = self.route(*["LOW"] * 32, None)
        self.assertEqual(self.item(gap, limit).exclusionReason, "FORECAST_UNAVAILABLE")
        self.assertIsNone(self.item(self.route("LOW", "LOW"), limit).exclusionReason)

    def test_ranking_rules_depend_on_when_the_trip_was_saved(self):
        rules = TripRoutesService._ranking_rules
        with self.settings(RANKING_RULES_SINCE=self.SINCE):
            self.assertEqual(rules(self.SINCE - timedelta(seconds=1)), "PREVIOUS")
            self.assertEqual(rules(self.SINCE), "CURRENT")
        with self.settings(RANKING_RULES_SINCE=None):
            self.assertEqual(rules(self.SINCE), "PREVIOUS")

    def test_an_older_trip_keeps_its_recommendation(self):
        """The current rules would not choose this route, but nothing is ranked."""
        trip = SimpleNamespace(
            tripid=7,
            recommendedrouteid_id=5,
            createdat=self.SINCE - timedelta(days=1),
            routenote=None,
        )
        best = self.route("LOW", "LOW")
        best.routeid, best.routenumber = 6, 2
        saved = [self.route("SEVERE", "SEVERE"), best]
        query = Mock()
        for name in ("select_related", "annotate", "prefetch_related"):
            getattr(query, name).return_value = query
        query.order_by.return_value = saved
        with (
            patch("Restful_api.Services.route_service.Trip.objects") as trips,
            patch("Restful_api.Services.route_service.Route.objects") as routes,
            patch(
                "Restful_api.Services.route_service.load_severe_score",
                return_value=SEVERE_SCORE,
            ),
            self.settings(RANKING_RULES_SINCE=self.SINCE),
        ):
            trips.filter.return_value.first.return_value = trip
            routes.filter.return_value = query
            response = self.client.get("/api/trips/7/routes/").json()
        self.assertEqual(response["rankingRules"], "PREVIOUS")
        self.assertEqual(response["maxMissingForecastPercentage"], 0)
        self.assertEqual(response["recommendedRouteId"], 5)
        self.assertEqual(response["routeRejections"], [])
        self.assertEqual(
            response["routeLimits"],
            {
                "maxRoutes": 3,
                "maxExtraTimePercentage": 25,
                "maxSimilarityPercentage": 70,
                "similarityToleranceMiles": 5,
            },
        )
        self.assertEqual([r["isRecommended"] for r in response["routes"]], [True, False])


class TripStorageTests(SimpleTestCase):
    def test_the_timeline_and_the_arrival_are_saved_once_per_hour(self):
        def at(hour):
            return SimpleNamespace(forecast_time=DEPARTURE + timedelta(hours=hour))

        def saved(arrival):
            result = SimpleNamespace(
                hourly=[at(hour) for hour in range(49)],
                forecast=None if arrival is None else at(arrival),
            )
            return list(TripStorageService._forecasts_to_save(result))

        self.assertEqual(len(saved(arrival=20)), 49)
        self.assertEqual(len(saved(arrival=60)), 50)
        self.assertEqual(len(saved(arrival=None)), 49)


class TripWeatherTests(SimpleTestCase):
    def get(self, forecasts, checkpoints=((3, 1, 10), (3, 1, 11), (4, 2, 12))):
        """forecasts: (checkpoint ID, hour, wind, rain, snow) as saved."""
        trip = SimpleNamespace(tripid=7, departuredatetime=DEPARTURE)
        rows = [
            (checkpoint_id, DEPARTURE + timedelta(hours=hour), *values)
            for checkpoint_id, hour, *values in forecasts
        ]
        module = "Restful_api.Services.trip_weather_service"
        with (
            patch(f"{module}.Trip.objects") as trips,
            patch(f"{module}.Weatherforecast.objects") as saved,
            patch.object(TripWeatherService, "_load_checkpoints", return_value=checkpoints),
        ):
            trips.filter.return_value.first.return_value = trip
            saved.filter.return_value.values_list.return_value = rows
            return self.client.get("/api/trips/7/weather/").json()

    def test_every_checkpoint_has_a_value_for_every_hour(self):
        wind = [
            (i, hour, Decimal(hour + i), 0, 0) for i in (10, 11, 12) for hour in range(49)
        ]
        weather = self.get(wind)
        self.assertEqual((weather["lastHour"], weather["hasHourlyForecasts"]), (48, True))
        self.assertEqual(weather["firstForecastTime"], "2027-01-04T06:00:00Z")
        self.assertEqual([len(r["checkpoints"]) for r in weather["routes"]], [2, 1])
        points = [item for route in weather["routes"] for item in route["checkpoints"]]
        self.assertEqual([item["windSpeed"][24] for item in points], [34, 35, 36])
        self.assertEqual([len(item["snowAmount"]) for item in points], [49] * 3)

    def test_missing_hours_and_values_are_null_and_never_zero(self):
        weather = self.get(
            [(10, 0, Decimal(5), None, 0), (10, 2, None, Decimal("0.25"), 0)]
        )
        first, second = weather["routes"][0]["checkpoints"]
        self.assertEqual(first["windSpeed"][:4], [5, None, None, None])
        self.assertEqual(first["rainAmount"][:4], [None, None, 0.25, None])
        self.assertEqual(second["windSpeed"], [None] * 49)

    def test_a_trip_saved_with_arrival_hours_only(self):
        weather = self.get([(10, 0, 5, 0, 0), (11, 1, 5, 0, 0), (12, 0, 5, 0, 0)])
        self.assertFalse(weather["hasHourlyForecasts"])

    def test_unknown_trip(self):
        with patch("Restful_api.Services.trip_weather_service.Trip.objects") as trips:
            trips.filter.return_value.first.return_value = None
            response = self.client.get("/api/trips/9/weather/")
        self.assertEqual(response.status_code, 404)


class RouteNoteTests(SimpleTestCase):
    def test_a_note_can_be_read_back(self):
        note = write_route_note({"SIMILAR": 2, "SLOW": 4})
        self.assertEqual(note, "SLOW:4;SIMILAR:2")
        self.assertEqual(
            [(item.reason, item.count) for item in read_route_note(note)],
            [("SLOW", 4), ("SIMILAR", 2)],
        )

    def test_three_routes_need_no_note(self):
        self.assertIsNone(write_route_note({}))
        self.assertEqual(read_route_note(None), [])

    def test_every_reason_fits_into_the_column(self):
        codes = ("SLOW", "SIMILAR", "BACKTRACK", "NO_ROAD", "PROVIDER")
        note = write_route_note(dict.fromkeys(codes, 6))
        self.assertEqual(len(read_route_note(note)), 5)
        self.assertLessEqual(len(note), 50)
        # With larger numbers the rarest reason is left out, never cut in half.
        note = write_route_note({code: 40 - i for i, code in enumerate(codes)})
        self.assertLessEqual(len(note), 50)
        self.assertEqual([i.reason for i in read_route_note(note)], list(codes[:4]))

    def test_a_note_written_by_hand_is_ignored(self):
        self.assertEqual(read_route_note("only two roads: sorry; ok"), [])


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

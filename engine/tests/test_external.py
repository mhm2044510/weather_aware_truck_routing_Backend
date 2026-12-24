from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import Mock, patch

import httpx
from django.test import SimpleTestCase, override_settings

from engine.services.external.geonames.client import GeoNamesClient
from engine.services.external.geonames.service import (
    GeoNamesService,
    LocationNotFoundError,
)
from engine.services.external.http import ExternalServiceError, get_json
from engine.services.external.open_meteo.client import OpenMeteoClient
from engine.services.external.open_meteo.service import OpenMeteoService
from engine.services.external.osrm.client import OSRMClient
from engine.services.external.osrm.service import OSRMService

from .factories import checkpoint, location

HTTP_GET = "engine.services.external.http.httpx.get"
UNITS = {"wind_speed_10m": "mp/h", "rain": "inch", "snowfall": "inch", "visibility": "ft"}


class HttpTests(SimpleTestCase):
    def assert_error(self, text, **mock):
        with patch(HTTP_GET, **mock):
            with self.assertRaisesRegex(ExternalServiceError, text):
                get_json("Provider", "https://example.test", {})

    def test_failures_become_external_service_errors(self):
        self.assert_error("in time", side_effect=httpx.ReadTimeout("x"))
        self.assert_error("not be reached", side_effect=httpx.ConnectError("x"))
        self.assert_error("invalid", return_value=httpx.Response(414, text="<html>"))
        self.assert_error(
            "HTTP 400: Impossible route",
            return_value=httpx.Response(400, json={"message": "Impossible route"}),
        )


@override_settings(GEONAMES_USERNAME="user")
class GeoNamesTests(SimpleTestCase):
    def city(self, name, population):
        return {
            "name": name,
            "adminName1": "Texas",
            "adminCode1": "TX",
            "lat": "32.7",
            "lng": "-96.8",
            "population": population,
        }

    def test_search_is_limited_to_us_cities_in_the_state(self):
        response = httpx.Response(200, json={"geonames": []})
        with patch(HTTP_GET, return_value=response) as get:
            GeoNamesClient().search_by_name("Dallas", "tx")
        params = get.call_args.kwargs["params"]
        self.assertEqual(params["country"], "US")
        self.assertEqual(params["featureClass"], "P")
        self.assertEqual(params["adminCode1"], "TX")
        self.assertEqual(params["name_equals"], "Dallas")

    def test_error_inside_a_successful_response(self):
        body = {"status": {"message": "daily limit exceeded", "value": 18}}
        with patch(HTTP_GET, return_value=httpx.Response(200, json=body)):
            with self.assertRaisesRegex(ExternalServiceError, "daily limit"):
                GeoNamesClient().search_by_prefix("Dal")

    @override_settings(GEONAMES_USERNAME="")
    def test_missing_username(self):
        with self.assertRaisesRegex(ExternalServiceError, "GEONAMES_USERNAME"):
            GeoNamesClient().search_by_prefix("Dal")

    def test_find_city_returns_the_most_populated_match(self):
        client = Mock()
        client.search_by_name.return_value = {
            "geonames": [self.city("Small", 10), self.city("Big", 900)]
        }
        found = GeoNamesService(client).find_city("Dallas", "TX")
        self.assertEqual((found.name, found.latitude), ("Big", 32.7))

    def test_unknown_city(self):
        client = Mock()
        client.search_by_name.return_value = {"geonames": []}
        with self.assertRaises(LocationNotFoundError):
            GeoNamesService(client).find_city("Nowhere", "TX")


class OSRMTests(SimpleTestCase):
    def test_request_sends_longitude_first(self):
        body = httpx.Response(200, json={"code": "Ok", "routes": []})
        with patch(HTTP_GET, return_value=body) as get:
            OSRMClient().request_routes(location(), location("Waco", 31.5, -97.1), 2)
        self.assertTrue(
            get.call_args.args[0].endswith(
                "/route/v1/driving/-96.800000,32.780000;-97.100000,31.500000"
            )
        )
        self.assertEqual(get.call_args.kwargs["params"]["alternatives"], 2)
        self.assertEqual(get.call_args.kwargs["params"]["geometries"], "geojson")

    def test_routes_are_normalized_to_miles_and_limited_to_three(self):
        item = {
            "distance": 160934.4,
            "duration": 5400.4,
            "geometry": {"type": "LineString", "coordinates": [[-96, 32], [-97, 32]]},
        }
        client = Mock()
        client.request_routes.return_value = {"routes": [item] * 4}
        routes = OSRMService(client).get_routes(location(), location())
        self.assertEqual([item.route_number for item in routes], [1, 2, 3])
        self.assertEqual(routes[0].distance_miles, Decimal(100))
        self.assertEqual(routes[0].api_duration_seconds, 5400)

    def test_no_routes(self):
        client = Mock()
        client.request_routes.return_value = {"routes": []}
        with self.assertRaises(ExternalServiceError):
            OSRMService(client).get_routes(location(), location())


class OpenMeteoTests(SimpleTestCase):
    now = datetime(2027, 1, 4, 5, 0, tzinfo=timezone.utc)

    def response(self, days, units=UNITS):
        midnight = int(self.now.replace(hour=0).timestamp())
        hours = range(days * 24)
        return {
            "hourly_units": units,
            "hourly": {
                "time": [midnight + 3600 * hour for hour in hours],
                "wind_speed_10m": [float(hour) for hour in hours],
                "rain": [0.246 for _ in hours],
                "snowfall": [None for _ in hours],
            },
        }

    def service(self, **options):
        client = Mock()
        client.request_forecasts.side_effect = lambda places, days: [
            self.response(days, **options) for _ in places
        ]
        return OpenMeteoService(client), client

    def test_a_single_location_is_returned_as_a_list(self):
        with patch(HTTP_GET, return_value=httpx.Response(200, json={"hourly": {}})) as get:
            result = OpenMeteoClient().request_forecasts([(35.0, -100.0)], 1)
        self.assertEqual(result, [{"hourly": {}}])
        params = get.call_args.kwargs["params"]
        self.assertEqual(params["wind_speed_unit"], "mph")
        self.assertEqual(params["temperature_unit"], "fahrenheit")
        self.assertEqual(params["precipitation_unit"], "inch")

    def test_forecast_covers_the_hour_of_arrival(self):
        service, client = self.service()
        # Departure is 06:00, so arrivals are 06:00, 06:20 and 08:20 the next day.
        points = [checkpoint(0), checkpoint(20, 1 / 3), checkpoint(900, 26 + 1 / 3)]
        first, second, third = service.get_forecasts(points, self.now)
        self.assertEqual(client.request_forecasts.call_args.args[1], 2)
        self.assertEqual(client.request_forecasts.call_count, 1)
        self.assertEqual(first.wind_speed_mph, 6)
        self.assertEqual(second.wind_speed_mph, 7)
        self.assertEqual(third.wind_speed_mph, 24 + 9)
        self.assertEqual(first.rain_in_per_hour, Decimal("0.246"))
        self.assertIsNone(first.snow_in_per_hour)
        self.assertEqual(first.visibility_unit, "ft")

    def test_arrival_outside_the_forecast_has_none(self):
        service, client = self.service()
        points = [checkpoint(0), checkpoint(1, 24 * 20), checkpoint(2, -48)]
        result = service.get_forecasts(points, self.now)
        self.assertEqual(client.request_forecasts.call_args.args[1], 16)
        self.assertIsNotNone(result[0])
        self.assertEqual(result[1:], [None, None])

    @override_settings(OPEN_METEO_MAX_LOCATIONS_PER_REQUEST=2)
    def test_large_requests_are_split(self):
        service, client = self.service()
        points = [checkpoint(i, i) for i in range(5)]
        winds = [f.wind_speed_mph for f in service.get_forecasts(points, self.now)]
        self.assertEqual(client.request_forecasts.call_count, 3)
        self.assertEqual(winds, [6, 7, 8, 9, 10])

    def test_unexpected_unit_is_rejected(self):
        service, _ = self.service(units=UNITS | {"rain": "mm"})
        with self.assertRaisesRegex(ExternalServiceError, "rain in mm"):
            service.get_forecasts([checkpoint(0)], self.now)

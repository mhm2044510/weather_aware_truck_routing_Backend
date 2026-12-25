from dataclasses import asdict

from rest_framework.response import Response
from rest_framework.views import APIView

from ..Services.trip_weather_service import TripWeatherService
from ..swagger import weather_docs


class TripWeatherEndpoint(APIView):
    """GET /api/trips/{tripId}/weather/"""

    @weather_docs
    def get(self, request, trip_id):
        return Response(asdict(TripWeatherService().get_weather(trip_id)))

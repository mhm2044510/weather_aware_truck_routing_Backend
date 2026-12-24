from dataclasses import asdict

from rest_framework.response import Response
from rest_framework.views import APIView

from ..Services.route_service import TripRoutesService
from ..swagger import routes_docs


class TripRoutesEndpoint(APIView):
    """GET /api/trips/{tripId}/routes/"""

    @routes_docs
    def get(self, request, trip_id):
        return Response(asdict(TripRoutesService().get_routes(trip_id)))

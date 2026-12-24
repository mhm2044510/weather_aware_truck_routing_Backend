from dataclasses import asdict

from rest_framework.response import Response
from rest_framework.views import APIView

from ..Services.checkpoint_service import TripCheckpointsService
from ..swagger import checkpoints_docs


class TripCheckpointsEndpoint(APIView):
    """GET /api/trips/{tripId}/checkpoints/"""

    @checkpoints_docs
    def get(self, request, trip_id):
        return Response(asdict(TripCheckpointsService().get_checkpoints(trip_id)))

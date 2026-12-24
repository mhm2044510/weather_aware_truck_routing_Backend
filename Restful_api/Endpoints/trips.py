from dataclasses import asdict

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ..Data.Requests.plan_trip_request import PlanTripRequest
from ..Data.Requests.trip_list_request import TripListRequest
from ..Services.trip_planning_service import TripPlanningService
from ..Services.trip_reading_service import TripReadingService
from ..swagger import plan_docs, trip_details_docs, trip_list_docs


class PlanTripEndpoint(APIView):
    """POST /api/trips/plan/"""

    @plan_docs
    def post(self, request):
        body = PlanTripRequest(data=request.data)
        body.is_valid(raise_exception=True)
        result = TripPlanningService().plan_trip(body.validated_data)
        return Response(asdict(result), status=status.HTTP_201_CREATED)


class TripListEndpoint(APIView):
    """GET /api/trips/?page=1&pageSize=20"""

    @trip_list_docs
    def get(self, request):
        query = TripListRequest(data=request.query_params)
        query.is_valid(raise_exception=True)
        result = TripReadingService().list_trips(
            page=query.validated_data["page"],
            page_size=query.validated_data["pageSize"],
        )
        return Response(asdict(result))


class TripDetailsEndpoint(APIView):
    """GET /api/trips/{tripId}/"""

    @trip_details_docs
    def get(self, request, trip_id):
        return Response(asdict(TripReadingService().get_trip(trip_id)))

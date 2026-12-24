from dataclasses import asdict

from rest_framework.response import Response
from rest_framework.views import APIView

from ..Data.Requests.city_search_request import CitySearchRequest
from ..Services.location_service import LocationService
from ..swagger import cities_docs, states_docs


class StatesEndpoint(APIView):
    """GET /api/locations/states/"""

    @states_docs
    def get(self, request):
        return Response(asdict(LocationService().get_states()))


class CitiesEndpoint(APIView):
    """GET /api/locations/cities/?state=TX&search=Dal"""

    @cities_docs
    def get(self, request):
        query = CitySearchRequest(data=request.query_params)
        query.is_valid(raise_exception=True)
        return Response(asdict(LocationService().search_cities(**query.validated_data)))

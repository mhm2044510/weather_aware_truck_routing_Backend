from engine.services.external.geonames.service import GeoNamesService

from ..Data.Responses.cities_response import CitiesResponse, CityItem
from ..Data.Responses.states_response import StateItem, StatesResponse
from ..us_states import US_STATES


class LocationService:
    def __init__(self, geonames_service=None):
        self.geonames_service = geonames_service or GeoNamesService()

    def get_states(self):
        return StatesResponse(
            states=[StateItem(code, name) for code, name in US_STATES.items()]
        )

    def search_cities(self, state, search):
        locations = self.geonames_service.search_cities(search, state)
        return CitiesResponse(cities=[self._to_item(place) for place in locations])

    @staticmethod
    def _to_item(place):
        return CityItem(
            name=place.name,
            stateCode=place.state_code,
            latitude=place.latitude,
            longitude=place.longitude,
        )

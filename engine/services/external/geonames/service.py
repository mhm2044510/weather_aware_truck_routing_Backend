"""GeoNames service: turns GeoNames responses into internal locations.

Responsibilities:
- Process GeoNames responses and normalize city information.
- Extract the city's name, state, state code, latitude and longitude.
- Return a consistent internal location structure.

Must not calculate routes or weather, or make route selection decisions.
"""

from dataclasses import dataclass

from ..http import ExternalServiceError
from .client import GeoNamesClient


class LocationNotFoundError(Exception):
    """No US city matches the requested name and state."""


@dataclass(frozen=True)
class Location:
    name: str
    state: str
    state_code: str
    latitude: float
    longitude: float


class GeoNamesService:
    def __init__(self, client=None):
        self.client = client or GeoNamesClient()

    def search_cities(self, text, state_code=None):
        """Return cities matching what the user typed, most populated first."""
        return self._to_locations(self.client.search_by_prefix(text, state_code))

    def find_city(self, city, state_code):
        """Return the most populated city with this name in the state."""
        locations = self._to_locations(self.client.search_by_name(city, state_code))
        if not locations:
            raise LocationNotFoundError(f"City not found: {city}, {state_code}")
        return locations[0]

    def _to_locations(self, response):
        items = sorted(
            response["geonames"],
            key=lambda item: item.get("population") or 0,
            reverse=True,
        )
        return [self._to_location(item) for item in items]

    @staticmethod
    def _to_location(item):
        try:
            return Location(
                name=item["name"],
                state=item["adminName1"],
                state_code=item["adminCode1"],
                latitude=float(item["lat"]),
                longitude=float(item["lng"]),
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ExternalServiceError("GeoNames returned an incomplete city.") from error

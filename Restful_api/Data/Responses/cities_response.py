from dataclasses import dataclass


@dataclass(frozen=True)
class CityItem:
    name: str
    stateCode: str
    latitude: float
    longitude: float


@dataclass(frozen=True)
class CitiesResponse:
    cities: list[CityItem]

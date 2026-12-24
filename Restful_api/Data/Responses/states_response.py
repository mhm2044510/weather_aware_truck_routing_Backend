from dataclasses import dataclass


@dataclass(frozen=True)
class StateItem:
    code: str
    name: str


@dataclass(frozen=True)
class StatesResponse:
    states: list[StateItem]

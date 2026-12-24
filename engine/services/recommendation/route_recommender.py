"""Route recommender: chooses between evaluated routes.

Responsibilities:
- Receive evaluated routes and their checkpoint risk results.
- Apply the project's route evaluation and recommendation rules.
- Return the recommended route and the supporting evaluation information.

Scoring formulas, risk weights, time-versus-safety weights, thresholds and
tie-breaking rules must be supplied by the project owner.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from itertools import pairwise

from engine.models import Risklevel

from ..checkpoint.eta_calculator import Stop
from ..external.osrm.service import RouteData
from ..risk.checkpoint_analyzer import CheckpointRiskResult
from ..risk.rules import highest_level

# Values of exclusion_reason.
NO_TRAVEL = "NO_TRAVEL"
FORECAST_UNAVAILABLE = "FORECAST_UNAVAILABLE"


@dataclass(frozen=True)
class RouteEvaluation:
    route: RouteData
    checkpoints: list[CheckpointRiskResult]
    stops: list[Stop]
    estimated_arrival: datetime
    estimated_travel_minutes: int
    worst_risk: Risklevel | None  # among the checkpoints with a complete forecast
    risk_percentages: dict[str, Decimal]  # risklevel.code -> % of the route's miles
    percentage_without_forecast: Decimal
    exclusion_reason: str | None  # None when the route can be recommended


@dataclass(frozen=True)
class Recommendation:
    recommended: RouteEvaluation | None
    evaluations: list[RouteEvaluation]


class RouteRecommender:
    def __init__(self, no_travel_code="NO_TRAVEL"):
        # risklevel.code that rules a route out.
        self.no_travel_code = no_travel_code

    def evaluate(self, route, checkpoints, stops, departuredatetime):
        """Summarize one route from its checkpoint risk results."""
        arrival = checkpoints[-1].checkpoint.estimated_arrival
        travel_time = arrival - departuredatetime
        levels = [item.final for item in checkpoints if item.final is not None]
        percentages = self._percentages(checkpoints)
        return RouteEvaluation(
            route=route,
            checkpoints=checkpoints,
            stops=stops,
            estimated_arrival=arrival,
            estimated_travel_minutes=round(travel_time.total_seconds() / 60),
            worst_risk=highest_level(levels) if levels else None,
            percentage_without_forecast=percentages.pop(None, Decimal(0)),
            risk_percentages=percentages,
            exclusion_reason=self._exclusion_reason(checkpoints),
        )

    def recommend(self, evaluations):
        """Recommend the lowest worst risk, then the smallest share of the route
        at that risk, then the earliest arrival. May recommend no route."""
        eligible = [item for item in evaluations if item.exclusion_reason is None]
        return Recommendation(
            recommended=min(eligible, key=self._rank, default=None),
            evaluations=evaluations,
        )

    @staticmethod
    def _rank(evaluation):
        worst = evaluation.worst_risk
        return (
            worst.severityorder,
            evaluation.risk_percentages[worst.code],
            evaluation.estimated_arrival,
            evaluation.route.route_number,
        )

    def _exclusion_reason(self, checkpoints):
        if any(self._is_no_travel(item) for item in checkpoints):
            return NO_TRAVEL
        if any(item.final is None for item in checkpoints):
            return FORECAST_UNAVAILABLE
        return None

    def _is_no_travel(self, item):
        # One NO_TRAVEL value is enough, even when other values are missing.
        levels = (item.wind, item.rain, item.snow, item.load)
        return any(level and level.code == self.no_travel_code for level in levels)

    def _percentages(self, checkpoints):
        """Share of the route's miles at each risk level, to two decimals.

        Every mile takes the risk of its nearest checkpoint. The key None holds
        the share without a complete forecast.
        """
        miles = defaultdict(Decimal)
        for item, length in zip(checkpoints, self._miles_covered(checkpoints)):
            miles[item.final.code if item.final else None] += length
        total = sum(miles.values())
        return {
            code: (length / total * 100).quantize(Decimal("0.01"))
            for code, length in miles.items()
        }

    @staticmethod
    def _miles_covered(checkpoints):
        positions = [item.checkpoint.distance_from_start_miles for item in checkpoints]
        middles = [(start + end) / 2 for start, end in pairwise(positions)]
        edges = [positions[0], *middles, positions[-1]]
        return [end - start for start, end in pairwise(edges)]

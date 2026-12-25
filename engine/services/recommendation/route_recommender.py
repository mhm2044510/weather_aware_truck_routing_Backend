"""Route recommender: chooses between evaluated routes.

Responsibilities:
- Receive evaluated routes and their checkpoint risk results.
- Apply the project's route evaluation and recommendation rules.
- Return the recommended route and the supporting evaluation information.

The weight of each risk level is its score in the risklevel table.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from itertools import pairwise

from django.conf import settings

from engine.models import Risklevel

from ..checkpoint.eta_calculator import Stop
from ..external.osrm.service import RouteData
from ..risk.checkpoint_analyzer import CheckpointRiskResult
from ..risk.rules import NO_TRAVEL, highest_level

# Values of exclusion_reason. FORECAST_UNAVAILABLE means that more of the route has
# no complete forecast than the limit allows.
FORECAST_UNAVAILABLE = "FORECAST_UNAVAILABLE"

# Values of risklevel.code whose miles are ranked before the average risk.
SEVERE = "SEVERE"
HIGH = "HIGH"

# The precision at which checkpoint.distancefromstart is saved. Measuring from it
# gives a planned trip and the same trip read from the database equal results.
POSITION_PRECISION = Decimal("0.01")


@dataclass(frozen=True)
class RiskExposure:
    """How many of a route's miles lie at each risk level, at full precision."""

    # risklevel.code -> miles. The key None holds the miles without a complete
    # forecast. Every mile of the route is in exactly one entry.
    miles: dict[str | None, Decimal]
    # Mean risklevel.score of all miles, with the Severe score for the miles
    # without a forecast. None when a level has no score (NO_TRAVEL).
    average_risk: Decimal | None

    @property
    def total_miles(self):
        return sum(self.miles.values())

    def whole_miles(self, *codes):
        """The miles at these levels together, as the ranking compares them."""
        miles = sum((self.miles.get(code, Decimal(0)) for code in codes), Decimal(0))
        return int(miles.quantize(Decimal(1), rounding=ROUND_HALF_UP))

    def ranked_severe_miles(self):
        """Severe miles and the miles without a forecast, which could be Severe."""
        return self.whole_miles(SEVERE, None)

    def missing_miles(self):
        """Miles without a complete forecast, to two decimals."""
        missing = self.miles.get(None, Decimal(0))
        return missing.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def percentages(self):
        """Share of the route at each level, to two decimals."""
        total = self.total_miles
        return {
            code: (length / total * 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
            for code, length in self.miles.items()
        }

    def is_missing_more_than(self, percentage):
        """Compare the missing share, unrounded, with a percentage of the route."""
        return self.miles.get(None, Decimal(0)) * 100 > self.total_miles * percentage


def load_severe_score():
    """Return the current score of the Severe level from the risklevel table.

    Miles without a complete forecast are ranked with it, never like Low ones.
    """
    return Risklevel.objects.get(code=SEVERE).score


def measure_exposure(positions, levels, missing_forecast_score):
    """Measure a route from its checkpoints' miles from the start and final risks.

    Every mile takes the risk of its nearest checkpoint, so each checkpoint covers
    the road between the middles of its two neighbouring stretches. A level is None
    when the checkpoint has no complete forecast. Its miles count with
    missing_forecast_score in the average risk.
    """
    positions = [
        position.quantize(POSITION_PRECISION, rounding=ROUND_HALF_UP)
        for position in positions
    ]
    middles = [(start + end) / 2 for start, end in pairwise(positions)]
    edges = [positions[0], *middles, positions[-1]]
    lengths = [end - start for start, end in pairwise(edges)]

    miles = defaultdict(Decimal)
    for level, length in zip(levels, lengths, strict=True):
        miles[level.code if level else None] += length
    scores = [level.score if level else missing_forecast_score for level in levels]
    average = None
    if None not in scores:
        weighted = sum(score * length for score, length in zip(scores, lengths))
        average = weighted / sum(lengths)
    return RiskExposure(miles=dict(miles), average_risk=average)


def find_exclusion_reason(has_no_travel, exposure, max_missing_percentage):
    """Why a route cannot be recommended, or None when it can."""
    if has_no_travel:
        return NO_TRAVEL
    if exposure.is_missing_more_than(max_missing_percentage):
        return FORECAST_UNAVAILABLE
    return None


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
    exposure: RiskExposure
    exclusion_reason: str | None  # None when the route can be recommended


@dataclass(frozen=True)
class Recommendation:
    recommended: RouteEvaluation | None
    evaluations: list[RouteEvaluation]


class RouteRecommender:
    def __init__(
        self,
        no_travel_code=NO_TRAVEL,
        max_missing_percentage=None,
        missing_forecast_score=None,
    ):
        # risklevel.code that rules a route out.
        self.no_travel_code = no_travel_code
        # Score of the miles without a forecast. Read from the database unless given.
        if missing_forecast_score is None:
            missing_forecast_score = load_severe_score()
        self.missing_forecast_score = missing_forecast_score
        # Share of a route that may have no complete forecast.
        if max_missing_percentage is None:
            max_missing_percentage = settings.MAX_MISSING_FORECAST_PERCENT
        self.max_missing_percentage = max_missing_percentage

    def evaluate(self, route, checkpoints, stops, departuredatetime):
        """Summarize one route from its checkpoint risk results."""
        arrival = checkpoints[-1].checkpoint.estimated_arrival
        travel_time = arrival - departuredatetime
        levels = [item.final for item in checkpoints if item.final is not None]
        exposure = measure_exposure(
            [item.checkpoint.distance_from_start_miles for item in checkpoints],
            [item.final for item in checkpoints],
            self.missing_forecast_score,
        )
        percentages = exposure.percentages()
        return RouteEvaluation(
            route=route,
            checkpoints=checkpoints,
            stops=stops,
            estimated_arrival=arrival,
            estimated_travel_minutes=round(travel_time.total_seconds() / 60),
            worst_risk=highest_level(levels) if levels else None,
            percentage_without_forecast=percentages.pop(None, Decimal(0)),
            risk_percentages=percentages,
            exposure=exposure,
            exclusion_reason=find_exclusion_reason(
                any(self._is_no_travel(item) for item in checkpoints),
                exposure,
                self.max_missing_percentage,
            ),
        )

    def recommend(self, evaluations):
        """Recommend the fewest Severe miles, then the fewest High miles, then the
        lowest average risk, then the least missing weather data, then the shortest
        travel time. Miles without weather data count as Severe. May recommend no
        route."""
        eligible = [item for item in evaluations if item.exclusion_reason is None]
        return Recommendation(
            recommended=min(eligible, key=self._rank, default=None),
            evaluations=evaluations,
        )

    @staticmethod
    def _rank(evaluation):
        exposure = evaluation.exposure
        return (
            exposure.ranked_severe_miles(),
            exposure.whole_miles(HIGH),
            exposure.average_risk,
            exposure.missing_miles(),
            evaluation.estimated_travel_minutes,
            evaluation.route.route_number,
        )

    def _is_no_travel(self, item):
        # One NO_TRAVEL value is enough, even when other values are missing.
        levels = (item.wind, item.rain, item.snow, item.load)
        return any(level and level.code == self.no_travel_code for level in levels)

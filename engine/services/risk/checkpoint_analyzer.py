"""Checkpoint analyzer: final risk result for one checkpoint.

Responsibilities:
- Combine checkpoint information, weather results and load results.
- Apply the project's checkpoint risk evaluation rules.
- Return the final checkpoint risk result.

Must not contain invented aggregation formulas or thresholds.
"""

from dataclasses import dataclass, field

from engine.models import Risklevel

from ..checkpoint.eta_calculator import TimedCheckpoint
from ..external.open_meteo.service import Forecast
from .rules import NO_TRAVEL, highest_level


@dataclass(frozen=True)
class CheckpointRiskResult:
    checkpoint: TimedCheckpoint
    forecast: Forecast | None  # for the hour of arrival, which decides the risk
    wind: Risklevel | None
    rain: Risklevel | None
    snow: Risklevel | None
    load: Risklevel | None  # None when no load rule applies
    final: Risklevel | None  # None when a missing value could change it
    # Every hour of the trip's timeline. Shown to the user, never used for the risk.
    hourly: list[Forecast] = field(default_factory=list)


class CheckpointAnalyzer:
    def analyze(self, checkpoint, forecast, weather_risk, load_risk, hourly=()):
        """Combine one checkpoint's results. The final risk is the most severe."""
        return CheckpointRiskResult(
            checkpoint=checkpoint,
            forecast=forecast,
            wind=weather_risk.wind,
            rain=weather_risk.rain,
            snow=weather_risk.snow,
            load=load_risk,
            final=self._final_risk(weather_risk, load_risk),
            hourly=list(hourly),
        )

    @staticmethod
    def _final_risk(weather_risk, load_risk):
        levels = [weather_risk.wind, weather_risk.rain, weather_risk.snow]
        known = [level for level in (*levels, load_risk) if level is not None]
        highest = highest_level(known) if known else None
        # Nothing is more severe, so the missing values cannot change NO_TRAVEL.
        if highest and highest.code == NO_TRAVEL:
            return highest
        return None if None in levels else highest

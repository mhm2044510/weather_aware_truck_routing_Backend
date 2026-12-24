"""Checkpoint analyzer: final risk result for one checkpoint.

Responsibilities:
- Combine checkpoint information, weather results and load results.
- Apply the project's checkpoint risk evaluation rules.
- Return the final checkpoint risk result.

Must not contain invented aggregation formulas or thresholds.
"""

from dataclasses import dataclass

from engine.models import Risklevel

from ..checkpoint.eta_calculator import TimedCheckpoint
from ..external.open_meteo.service import Forecast
from .rules import highest_level


@dataclass(frozen=True)
class CheckpointRiskResult:
    checkpoint: TimedCheckpoint
    forecast: Forecast | None
    wind: Risklevel | None
    rain: Risklevel | None
    snow: Risklevel | None
    load: Risklevel | None  # None when no load rule applies
    final: Risklevel | None  # None when the forecast is missing or incomplete


class CheckpointAnalyzer:
    def analyze(self, checkpoint, forecast, weather_risk, load_risk):
        """Combine one checkpoint's results. The final risk is the most severe."""
        return CheckpointRiskResult(
            checkpoint=checkpoint,
            forecast=forecast,
            wind=weather_risk.wind,
            rain=weather_risk.rain,
            snow=weather_risk.snow,
            load=load_risk,
            final=self._final_risk(weather_risk, load_risk),
        )

    @staticmethod
    def _final_risk(weather_risk, load_risk):
        levels = [weather_risk.wind, weather_risk.rain, weather_risk.snow]
        if None in levels:
            return None
        if load_risk is not None:
            levels.append(load_risk)
        return highest_level(levels)

"""Weather classifier: weather risk classification.

Responsibilities:
- Receive normalized weather data.
- Apply the classification rules defined by the project (weatherriskrule).
- Return the corresponding weather risk classifications.

Must not contain invented thresholds or rules.
"""

from dataclasses import dataclass

from engine.models import Risklevel, Weatherriskrule

from .rules import RiskRuleError, highest_level, in_range, require_unit

# weathercondition.code -> unit of the values this service receives.
CONDITION_UNITS = {"WIND": "MPH", "RAIN": "IN/HR", "SNOW": "IN/HR"}


@dataclass(frozen=True)
class WeatherRisk:
    """Risk level for each condition. None means the forecast has no value."""

    wind: Risklevel | None
    rain: Risklevel | None
    snow: Risklevel | None


class WeatherClassifier:
    def __init__(self, rules=None):
        if rules is None:
            rules = Weatherriskrule.objects.select_related(
                "weatherconditionid", "risklevelid", "unitid"
            )
        self.rules = self._group_by_condition(rules)

    def classify(self, forecast):
        """Classify the wind, rain and snow of one forecast."""
        if forecast is None:
            return WeatherRisk(wind=None, rain=None, snow=None)
        return WeatherRisk(
            wind=self._classify_value("WIND", forecast.wind_speed_mph),
            rain=self._classify_value("RAIN", forecast.rain_in_per_hour),
            snow=self._classify_value("SNOW", forecast.snow_in_per_hour),
        )

    @staticmethod
    def _group_by_condition(rules):
        grouped = {code: [] for code in CONDITION_UNITS}
        for rule in rules:
            code = rule.weatherconditionid.code
            if code in grouped:
                require_unit(f"{code} rule", rule.unitid, CONDITION_UNITS[code])
                grouped[code].append(rule)
        return grouped

    def _classify_value(self, code, value):
        if value is None:
            return None
        matches = [
            rule.risklevelid
            for rule in self.rules[code]
            if in_range(
                value,
                rule.minvalue,
                rule.maxvalue,
                rule.mininclusive,
                rule.maxinclusive,
            )
        ]
        if not matches:
            raise RiskRuleError(f"No {code} rule covers the value {value}.")
        return highest_level(matches)

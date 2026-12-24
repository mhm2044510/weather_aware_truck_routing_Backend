"""Load evaluator: load-related risk.

Responsibilities:
- Receive truck load information.
- Apply the load rules defined by the project (loadriskrule).
- Return the corresponding load evaluation result.

Must not contain invented thresholds or formulas.
"""

from decimal import Decimal

from engine.models import Loadriskrule

from .rules import highest_level, in_range, require_unit


class LoadEvaluator:
    def __init__(self, rules=None):
        if rules is None:
            rules = Loadriskrule.objects.select_related(
                "risklevelid", "windunitid", "loadunitid"
            )
        self.rules = list(rules)
        for rule in self.rules:
            require_unit("Load rule wind speed", rule.windunitid, "MPH")
            require_unit("Load rule weight", rule.loadunitid, "LB")

    def evaluate(self, loadweight, wind_speed_mph):
        """Return the load risk level, or None when no rule applies.

        loadweight is in pounds.
        """
        if wind_speed_mph is None:
            return None
        weight = Decimal(str(loadweight))
        matches = [
            rule.risklevelid
            for rule in self.rules
            if self._matches(rule, weight, wind_speed_mph)
        ]
        return highest_level(matches) if matches else None

    @staticmethod
    def _matches(rule, weight, wind):
        return in_range(
            wind,
            rule.minwindspeed,
            rule.maxwindspeed,
            rule.minwindinclusive,
            rule.maxwindinclusive,
        ) and in_range(
            weight,
            rule.minloadweight,
            rule.maxloadweight,
            rule.minloadinclusive,
            rule.maxloadinclusive,
        )

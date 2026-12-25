"""Helpers shared by the risk services. The rules come from the database."""

# risklevel.code of the level that forbids travel.
NO_TRAVEL = "NO_TRAVEL"


class RiskRuleError(Exception):
    """The configured risk rules are incomplete or use an unexpected unit."""


def in_range(value, minimum, maximum, min_inclusive, max_inclusive):
    """Check a value against a rule's range. A NULL limit means unlimited."""
    if minimum is not None:
        if value < minimum or (value == minimum and not min_inclusive):
            return False
    if maximum is not None:
        if value > maximum or (value == maximum and not max_inclusive):
            return False
    return True


def highest_level(levels):
    """Return the risk level with the highest configured severityorder."""
    return max(levels, key=lambda level: level.severityorder)


def require_unit(rule_name, unit, expected_code):
    if unit is None or unit.code != expected_code:
        found = unit.code if unit else "no unit"
        raise RiskRuleError(f"{rule_name} uses {found}, expected {expected_code}.")

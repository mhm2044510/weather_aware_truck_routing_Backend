from decimal import Decimal

from django.test import SimpleTestCase

from engine.services.risk.checkpoint_analyzer import CheckpointAnalyzer
from engine.services.risk.load_evaluator import LoadEvaluator
from engine.services.risk.rules import RiskRuleError
from engine.services.risk.weather_classifier import WeatherClassifier, WeatherRisk

from .factories import LB, LEVELS, checkpoint, forecast, load_rules, weather_rules


class WeatherClassifierTests(SimpleTestCase):
    def assert_levels(self, condition, cases):
        classifier = WeatherClassifier(weather_rules())
        for value, expected in cases.items():
            risk = classifier.classify(forecast(**{condition: value}))
            self.assertEqual(getattr(risk, condition).code, expected, (condition, value))

    def test_wind_limits(self):
        self.assert_levels(
            "wind",
            {
                "0": "LOW",
                "24.9": "LOW",
                "25": "MODERATE",
                "35": "HIGH",
                "45": "SEVERE",
                "54.9": "SEVERE",
                "55": "NO_TRAVEL",
            },
        )

    def test_rain_limits(self):
        self.assert_levels(
            "rain",
            {
                "0.099": "LOW",
                "0.1": "MODERATE",
                "0.246": "MODERATE",
                "0.25": "HIGH",
                "0.5": "SEVERE",
                "1": "SEVERE",
                "1.001": "NO_TRAVEL",
            },
        )

    def test_snow_limits(self):
        self.assert_levels(
            "snow",
            {
                "0.49": "LOW",
                "0.5": "MODERATE",
                "1": "HIGH",
                "2": "SEVERE",
                "3": "SEVERE",
                "3.01": "NO_TRAVEL",
            },
        )

    def test_missing_values_are_not_classified(self):
        classifier = WeatherClassifier(weather_rules())
        self.assertEqual(classifier.classify(None), WeatherRisk(None, None, None))
        self.assertIsNone(classifier.classify(forecast(snow=None)).snow)

    def test_thresholds_come_from_the_rules(self):
        rules = weather_rules()
        for rule in rules:
            if rule.weatherconditionid.code == "WIND" and rule.minvalue == 0:
                rule.maxvalue = Decimal("10")
            if rule.weatherconditionid.code == "WIND" and rule.minvalue == 25:
                rule.minvalue = Decimal("10")
        risk = WeatherClassifier(rules).classify(forecast(wind="12"))
        self.assertEqual(risk.wind.code, "MODERATE")

    def test_gap_in_the_rules_is_reported(self):
        rules = [rule for rule in weather_rules() if rule.minvalue != 25]
        with self.assertRaisesRegex(RiskRuleError, "WIND"):
            WeatherClassifier(rules).classify(forecast(wind="30"))

    def test_unexpected_unit_is_reported(self):
        rules = weather_rules()
        rules[0].unitid = LB
        with self.assertRaisesRegex(RiskRuleError, "SNOW rule uses LB"):
            WeatherClassifier(rules)


class LoadEvaluatorTests(SimpleTestCase):
    def test_rules(self):
        evaluator = LoadEvaluator(load_rules())
        cases = {
            ("34.9", 80000): None,
            ("35", 40000): None,
            ("35", 40001): "SEVERE",
            ("45", 30000): None,
            ("45", 30001): "NO_TRAVEL",
            ("55", 1): "NO_TRAVEL",
        }
        for (wind, weight), expected in cases.items():
            level = evaluator.evaluate(weight, Decimal(wind))
            self.assertEqual(level and level.code, expected, (wind, weight))
        self.assertIsNone(evaluator.evaluate(80000, None))


class CheckpointAnalyzerTests(SimpleTestCase):
    def final(self, wind, rain, snow, load=None):
        def level(code):
            return LEVELS[code] if code else None

        weather = WeatherRisk(level(wind), level(rain), level(snow))
        result = CheckpointAnalyzer().analyze(
            checkpoint(0), forecast(), weather, level(load)
        )
        return result.final and result.final.code

    def test_final_risk_is_the_most_severe(self):
        self.assertEqual(self.final("LOW", "HIGH", "MODERATE"), "HIGH")
        self.assertEqual(self.final("HIGH", "LOW", "LOW", "SEVERE"), "SEVERE")
        self.assertEqual(self.final("NO_TRAVEL", "LOW", "LOW", "SEVERE"), "NO_TRAVEL")

    def test_missing_weather_leaves_the_final_risk_unknown(self):
        self.assertIsNone(self.final("LOW", None, "LOW"))
        self.assertIsNone(self.final("SEVERE", None, "LOW"))
        self.assertIsNone(self.final(None, None, None))

    def test_no_travel_is_certain_even_when_other_values_are_missing(self):
        self.assertEqual(self.final("NO_TRAVEL", None, None), "NO_TRAVEL")
        self.assertEqual(self.final("HIGH", None, "LOW", "NO_TRAVEL"), "NO_TRAVEL")

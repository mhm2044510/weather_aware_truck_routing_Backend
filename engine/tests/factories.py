"""Test data. The risk rules mirror the exported database rows."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from engine.models import (
    Loadriskrule,
    Risklevel,
    Unitofmeasurement,
    Weathercondition,
    Weatherriskrule,
)
from engine.services.checkpoint.eta_calculator import DrivingRules, TimedCheckpoint
from engine.services.external.geonames.service import Location
from engine.services.external.open_meteo.service import Forecast
from engine.services.external.osrm.service import RouteData

DEPARTURE = datetime(2027, 1, 4, 6, 0, tzinfo=timezone.utc)

LEVELS = {
    code: Risklevel(code=code, name=code, severityorder=order, score=score)
    for code, order, score in (
        ("LOW", 1, 0),
        ("MODERATE", 2, 1),
        ("HIGH", 3, 2),
        ("SEVERE", 4, 3),
        ("NO_TRAVEL", 5, None),
    )
}
# Given to the code under test, which otherwise reads it from the database.
SEVERE_SCORE = LEVELS["SEVERE"].score
_BY_ID = list(LEVELS.values())
MPH, IN_HR, LB = (
    Unitofmeasurement(code=code, name=code, symbol=code) for code in ("MPH", "IN/HR", "LB")
)
_CONDITIONS = {
    code: Weathercondition(code=code, name=code) for code in ("WIND", "RAIN", "SNOW")
}


def weather_rules():
    rows = (
        ("SNOW", 1, "0", "0.5", True, False, IN_HR),
        ("RAIN", 1, "0", "0.1", True, False, IN_HR),
        ("WIND", 1, "0", "25", True, False, MPH),
        ("SNOW", 2, "0.5", "1", True, False, IN_HR),
        ("RAIN", 2, "0.1", "0.25", True, False, IN_HR),
        ("WIND", 2, "25", "35", True, False, MPH),
        ("SNOW", 3, "1", "2", True, False, IN_HR),
        ("RAIN", 3, "0.25", "0.5", True, False, IN_HR),
        ("WIND", 3, "35", "45", True, False, MPH),
        ("SNOW", 4, "2", "3", True, True, IN_HR),
        ("RAIN", 4, "0.5", "1", True, True, IN_HR),
        ("WIND", 4, "45", "55", True, False, MPH),
        ("SNOW", 5, "3", None, False, False, IN_HR),
        ("RAIN", 5, "1", None, False, False, IN_HR),
        ("WIND", 5, "55", None, True, False, MPH),
    )
    return [
        Weatherriskrule(
            weatherconditionid=_CONDITIONS[code],
            risklevelid=_BY_ID[level - 1],
            minvalue=Decimal(low),
            maxvalue=Decimal(high) if high else None,
            mininclusive=low_in,
            maxinclusive=high_in,
            unitid=unit,
        )
        for code, level, low, high, low_in, high_in, unit in rows
    ]


def load_rules():
    rows = (("35", "45", "40000", 4), ("45", "55", "30000", 5), ("55", None, None, 5))
    return [
        Loadriskrule(
            minwindspeed=Decimal(low),
            maxwindspeed=Decimal(high) if high else None,
            windunitid=MPH,
            minloadweight=Decimal(weight) if weight else None,
            maxloadweight=None,
            loadunitid=LB,
            risklevelid=_BY_ID[level - 1],
            minwindinclusive=True,
            maxwindinclusive=False,
            minloadinclusive=False,
            maxloadinclusive=False,
        )
        for low, high, weight, level in rows
    ]


def driving_rules(**changes):
    values = {
        "breakinterval": 8,
        "breakduration": 30,
        "maxdailydrivinghours": 11,
        "dailyrestduration": 10,
        "maxondutyhours": 14,
        "weeklydrivinglimit": 70,
        "weeklycycleperiod": 8,
        "restartduration": 34,
    }
    return DrivingRules(**{k: Decimal(str(v)) for k, v in (values | changes).items()})


def route(miles="100", number=1, coordinates=((-100.0, 35.0), (-100.0, 36.0))):
    return RouteData(
        route_number=number,
        distance_miles=Decimal(miles),
        api_duration_seconds=3600,
        geometry={"type": "LineString", "coordinates": [list(c) for c in coordinates]},
    )


def location(name="Dallas", latitude=32.78, longitude=-96.8):
    return Location(name, "Texas", "TX", latitude, longitude)


def checkpoint(miles, hours=0, number=1):
    return TimedCheckpoint(
        sequence_number=number,
        distance_from_start_miles=Decimal(str(miles)),
        latitude=35.0,
        longitude=-100.0,
        estimated_arrival=DEPARTURE + timedelta(hours=hours),
    )


def forecast(wind="5", rain="0", snow="0"):
    def number(value):
        return None if value is None else Decimal(value)

    return Forecast(
        forecast_time=DEPARTURE,
        wind_speed_mph=number(wind),
        wind_gusts_mph=None,
        rain_in_per_hour=number(rain),
        snow_in_per_hour=number(snow),
        temperature_f=None,
        visibility=None,
        visibility_unit=None,
        precipitation_probability=None,
    )

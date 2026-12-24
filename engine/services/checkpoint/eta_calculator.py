"""ETA calculator: estimated arrival time for each checkpoint.

Responsibilities:
- Calculate the ETA from route information and the checkpoint's position.
- Return the ETA associated with each checkpoint.

Must not call external APIs, generate checkpoints or classify weather risks.
"""

from dataclasses import dataclass, fields
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fractions import Fraction

BREAK = "BREAK"
DAILY_REST = "DAILY_REST"
RESTART = "RESTART"


@dataclass(frozen=True)
class DrivingRules:
    """Break and rest parameters. Always supplied by the caller, no defaults."""

    breakinterval: Decimal  # driving hours before a break
    breakduration: Decimal  # minutes
    maxdailydrivinghours: Decimal  # hours
    dailyrestduration: Decimal  # hours
    maxondutyhours: Decimal  # hours since the end of the last rest, breaks included
    weeklydrivinglimit: Decimal  # driving hours within weeklycycleperiod
    weeklycycleperiod: Decimal  # days, as a rolling period
    restartduration: Decimal  # hours

    def __post_init__(self):
        for field in fields(self):
            value = getattr(self, field.name)
            if field.name == "breakduration":
                if value < 0:
                    raise ValueError("breakduration cannot be negative.")
            elif value <= 0:
                raise ValueError(f"{field.name} must be greater than zero.")
        if self.restartduration < self.dailyrestduration:
            raise ValueError("restartduration cannot be shorter than dailyrestduration.")


@dataclass(frozen=True)
class TimedCheckpoint:
    sequence_number: int
    distance_from_start_miles: Decimal
    latitude: float
    longitude: float
    estimated_arrival: datetime  # UTC


@dataclass(frozen=True)
class Stop:
    kind: str  # BREAK, DAILY_REST or RESTART
    start: datetime
    end: datetime
    distance_from_start_miles: Decimal


@dataclass(frozen=True)
class Schedule:
    checkpoints: list[TimedCheckpoint]
    stops: list[Stop]


class ETACalculator:
    def calculate(self, checkpoints, departuredatetime, drivingspeed, rules):
        """Return the arrival time at every checkpoint and the stops on the way.

        The driver is assumed to depart fully rested, with no driving hours
        already used in the weekly cycle.
        """
        if departuredatetime.tzinfo is None:
            raise ValueError("departuredatetime must include a time zone.")
        speed = _exact(drivingspeed)
        if speed <= 0:
            raise ValueError("drivingspeed must be greater than zero.")

        log = _DrivingLog(rules)
        timed = []
        previous_miles = Fraction(0)
        for checkpoint in checkpoints:
            miles = _exact(checkpoint.distance_from_start_miles)
            log.drive((miles - previous_miles) / speed)
            previous_miles = miles
            timed.append(self._to_timed(checkpoint, departuredatetime, log.now))
        stops = [self._to_stop(item, departuredatetime, speed) for item in log.stops]
        return Schedule(checkpoints=timed, stops=stops)

    @staticmethod
    def _to_timed(checkpoint, departure, hours):
        return TimedCheckpoint(
            sequence_number=checkpoint.sequence_number,
            distance_from_start_miles=checkpoint.distance_from_start_miles,
            latitude=checkpoint.latitude,
            longitude=checkpoint.longitude,
            estimated_arrival=_moment(departure, hours),
        )

    @staticmethod
    def _to_stop(item, departure, speed):
        kind, start, end, driven_hours = item
        miles = driven_hours * speed
        return Stop(
            kind=kind,
            start=_moment(departure, start),
            end=_moment(departure, end),
            distance_from_start_miles=Decimal(miles.numerator) / miles.denominator,
        )


class _DrivingLog:
    """Clock that advances by driving and inserts a stop when a limit is reached.

    Times are exact fractions of hours since departure, so rounding can never
    push the truck past a limit.
    """

    def __init__(self, rules):
        self.break_interval = _exact(rules.breakinterval)
        self.break_hours = _exact(rules.breakduration) / 60
        self.daily_limit = _exact(rules.maxdailydrivinghours)
        self.rest_hours = _exact(rules.dailyrestduration)
        self.duty_limit = _exact(rules.maxondutyhours)
        self.weekly_limit = _exact(rules.weeklydrivinglimit)
        self.cycle_hours = _exact(rules.weeklycycleperiod) * 24
        self.restart_hours = _exact(rules.restartduration)

        self.now = Fraction(0)
        self.driven = Fraction(0)
        self.driven_since_break = Fraction(0)
        self.driven_today = Fraction(0)
        self.duty_start = Fraction(0)
        self.driving_periods = []  # (start, end) since the last restart
        self.stops = []  # (kind, start, end, hours driven so far)

    def drive(self, hours):
        """Drive for the given hours, stopping whenever a limit is reached."""
        while hours > 0:
            available = min(
                self.break_interval - self.driven_since_break,
                self._hours_left_today(),
                self._hours_left_in_cycle(),
            )
            if available > 0:
                step = min(hours, available)
                self._advance_driving(step)
                hours -= step
            else:
                self._take_required_stop()

    def _hours_left_today(self):
        return min(
            self.daily_limit - self.driven_today,
            self.duty_limit - (self.now - self.duty_start),
        )

    def _hours_left_in_cycle(self):
        """Hours the truck can drive from now before reaching the weekly limit.

        Earlier driving drops out of the rolling period while the truck moves,
        which frees the same number of hours.
        """
        edge = self.now - self.cycle_hours
        recent = [
            (max(start, edge), end) for start, end in self.driving_periods if end > edge
        ]
        spare = self.weekly_limit - sum(end - start for start, end in recent)
        possible = Fraction(0)
        for start, end in recent:
            gap = start - edge
            if gap > spare:
                break
            spare -= gap
            possible += end - edge
            edge = end
        return possible + spare

    def _advance_driving(self, hours):
        self.driving_periods.append((self.now, self.now + hours))
        self.now += hours
        self.driven += hours
        self.driven_since_break += hours
        self.driven_today += hours

    def _take_required_stop(self):
        if self._hours_left_in_cycle() <= 0:
            self._stop(RESTART, self.restart_hours)
            self.driving_periods = []
            self._start_new_day()
        elif self._hours_left_today() <= 0 or self._break_would_end_the_day():
            self._stop(DAILY_REST, self.rest_hours)
            self._start_new_day()
        else:
            self._stop(BREAK, self.break_hours)
            self.driven_since_break = Fraction(0)

    def _break_would_end_the_day(self):
        return self.now + self.break_hours - self.duty_start >= self.duty_limit

    def _stop(self, kind, hours):
        self.stops.append((kind, self.now, self.now + hours, self.driven))
        self.now += hours

    def _start_new_day(self):
        self.driven_since_break = Fraction(0)
        self.driven_today = Fraction(0)
        self.duty_start = self.now


def _exact(value):
    return Fraction(str(value))


def _moment(departure, hours):
    seconds = round(hours * 3600)
    return departure.astimezone(timezone.utc) + timedelta(seconds=seconds)

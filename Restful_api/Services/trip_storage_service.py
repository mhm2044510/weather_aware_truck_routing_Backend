from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from engine.models import (
    Checkpoint,
    Checkpointrisk,
    Route,
    Routerisksummary,
    Trip,
    Unitofmeasurement,
    Weatherforecast,
)

from .errors import MissingLookupError
from .route_note import write_route_note

MILE, MPH, POUND, INCH_PER_HOUR = "MILE", "MPH", "LB", "IN/HR"
OPEN_METEO = "OPEN_METEO"
# A trip with three long routes has tens of thousands of hourly forecasts.
BATCH_SIZE = 1000


class TripStorageService:
    """Saves one Engine result. inspectdb models have no defaults, so every
    timestamp is set here."""

    def load_units(self):
        """Return the units that saving a trip needs, by code."""
        codes = (MILE, MPH, POUND, INCH_PER_HOUR)
        records = Unitofmeasurement.objects.filter(code__in=codes)
        units = {unit.code: unit for unit in records}
        missing = [code for code in codes if code not in units]
        if missing:
            raise MissingLookupError(
                f"unitofmeasurement has no record for: {', '.join(missing)}"
            )
        return units

    @transaction.atomic
    def save(self, request, plan, units):
        """Save the trip with all its routes and return the trip ID."""
        now = timezone.now()
        trip = self._save_trip(request, plan, units, now)
        for evaluation in plan.evaluations:
            route = self._save_route(trip, evaluation, units, now)
            self._save_risk_summary(route, evaluation, now)
            self._save_checkpoints(route, evaluation.checkpoints, units, now)
            if evaluation is plan.recommended:
                trip.recommendedrouteid = route
                trip.save(update_fields=["recommendedrouteid"])
        return trip.tripid

    @staticmethod
    def _save_trip(request, plan, units, now):
        return Trip.objects.create(
            origin=f"{plan.origin.name}, {plan.origin.state_code}",
            destination=f"{plan.destination.name}, {plan.destination.state_code}",
            departuredatetime=request.departuredatetime,
            loadweight=request.loadweight,
            loadunitid=units[POUND],
            drivingspeed=request.drivingspeed,
            drivingspeedunitid=units[MPH],
            samplinginterval=request.checkpoint_distance_miles,
            samplingunitid=units[MILE],
            breakinterval=request.rules.breakinterval,
            breakduration=request.rules.breakduration,
            maxdailydrivinghours=request.rules.maxdailydrivinghours,
            createdat=now,
            routenote=write_route_note(plan.route_rejections),
        )

    @staticmethod
    def _save_route(trip, evaluation, units, now):
        return Route.objects.create(
            tripid=trip,
            routenumber=evaluation.route.route_number,
            distance=evaluation.route.distance_miles,
            distanceunitid=units[MILE],
            apidurationseconds=evaluation.route.api_duration_seconds or None,
            geometry=evaluation.route.geometry,
            createdat=now,
        )

    @staticmethod
    def _save_risk_summary(route, evaluation, now):
        def share(code):
            return evaluation.risk_percentages.get(code, Decimal(0))

        Routerisksummary.objects.create(
            routeid=route,
            notravelpercentage=share("NO_TRAVEL"),
            severepercentage=share("SEVERE"),
            highpercentage=share("HIGH"),
            moderatepercentage=share("MODERATE"),
            lowpercentage=share("LOW"),
            # The table requires at least one minute.
            estimatedtraveltimeminutes=max(evaluation.estimated_travel_minutes, 1),
            evaluatedat=now,
        )

    def _save_checkpoints(self, route, results, units, now):
        checkpoints = Checkpoint.objects.bulk_create(
            self._to_checkpoint(route, result.checkpoint, now) for result in results
        )
        saved = list(zip(results, checkpoints, strict=True))
        forecasts = Weatherforecast.objects.bulk_create(
            (
                self._to_forecast(checkpoint, forecast, units, now)
                for result, checkpoint in saved
                for forecast in self._forecasts_to_save(result)
            ),
            batch_size=BATCH_SIZE,
        )
        by_hour = {(item.checkpointid_id, item.forecasttime): item for item in forecasts}
        Checkpointrisk.objects.bulk_create(
            self._to_risk(
                checkpoint,
                by_hour[checkpoint.checkpointid, result.forecast.forecast_time],
                result,
                now,
            )
            for result, checkpoint in saved
            if result.final is not None  # the table requires a final risk
        )

    @staticmethod
    def _forecasts_to_save(result):
        """The timeline and the hour of arrival, which can be later. The table allows
        one forecast per checkpoint and hour."""
        forecasts = [*result.hourly, *([result.forecast] if result.forecast else [])]
        return {item.forecast_time: item for item in forecasts}.values()

    @staticmethod
    def _to_checkpoint(route, point, now):
        return Checkpoint(
            routeid=route,
            sequencenumber=point.sequence_number,
            distancefromstart=point.distance_from_start_miles,
            latitude=point.latitude,
            longitude=point.longitude,
            estimatedarrival=point.estimated_arrival,
            createdat=now,
        )

    @staticmethod
    def _to_forecast(checkpoint, forecast, units, now):
        return Weatherforecast(
            checkpointid=checkpoint,
            forecasttime=forecast.forecast_time,
            windspeed=forecast.wind_speed_mph,
            windunitid=units[MPH],
            rainamount=forecast.rain_in_per_hour,
            rainunitid=units[INCH_PER_HOUR],
            snowamount=forecast.snow_in_per_hour,
            snowunitid=units[INCH_PER_HOUR],
            fetchedat=now,
            providercode=OPEN_METEO,
        )

    @staticmethod
    def _to_risk(checkpoint, forecast, result, now):
        return Checkpointrisk(
            checkpointid=checkpoint,
            weatherforecastid=forecast,
            windrisklevelid=result.wind,
            rainrisklevelid=result.rain,
            snowrisklevelid=result.snow,
            loadrisklevelid=result.load,
            finalrisklevelid=result.final,
            evaluatedat=now,
        )

from engine.models import Trip

from ..Data.Responses.trips_response import TripItem, TripListResponse
from .errors import TripNotFoundError


class TripReadingService:
    def list_trips(self, page, page_size):
        """Return one page of the saved trips, newest first."""
        start = (page - 1) * page_size
        trips = self._load_trips().order_by("-createdat", "-tripid")
        return TripListResponse(
            page=page,
            pageSize=page_size,
            totalCount=Trip.objects.count(),
            trips=[self._to_item(trip) for trip in trips[start : start + page_size]],
        )

    def get_trip(self, trip_id):
        trip = self._load_trips().filter(tripid=trip_id).first()
        if trip is None:
            raise TripNotFoundError(f"Trip {trip_id} does not exist.")
        return self._to_item(trip)

    @staticmethod
    def _load_trips():
        return Trip.objects.select_related(
            "loadunitid", "drivingspeedunitid", "samplingunitid"
        )

    @staticmethod
    def _to_item(trip):
        return TripItem(
            tripId=trip.tripid,
            origin=trip.origin,
            destination=trip.destination,
            departureDateTime=trip.departuredatetime,
            loadWeight=float(trip.loadweight),
            loadUnit=trip.loadunitid.symbol,
            drivingSpeed=float(trip.drivingspeed),
            drivingSpeedUnit=trip.drivingspeedunitid.symbol,
            checkpointInterval=float(trip.samplinginterval),
            checkpointIntervalUnit=trip.samplingunitid.symbol,
            breakInterval=float(trip.breakinterval),
            breakDurationMinutes=trip.breakduration,
            maxDailyDrivingHours=float(trip.maxdailydrivinghours),
            createdAt=trip.createdat,
            recommendedRouteId=trip.recommendedrouteid_id,
        )

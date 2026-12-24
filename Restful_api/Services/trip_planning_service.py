from engine.services.checkpoint.eta_calculator import DrivingRules
from engine.services.orchestration.trip_planner import TripPlanner, TripRequest

from ..Data.Responses.plan_trip_response import PlanTripResponse
from .errors import InvalidTripError
from .trip_storage_service import TripStorageService


class TripPlanningService:
    def __init__(self, planner=None, storage=None):
        self.planner = planner or TripPlanner()
        self.storage = storage or TripStorageService()

    def plan_trip(self, data):
        """Plan a trip with the Engine, save the result and return its ID.

        data is the validated content of a PlanTripRequest.
        """
        units = self.storage.load_units()  # fail before calling the providers
        try:
            request = self._to_engine_request(data)
            plan = self.planner.plan(request)
        # How the Engine reports invalid input, and dates too far in the future.
        except (ValueError, OverflowError) as error:
            raise InvalidTripError(str(error)) from error
        return PlanTripResponse(tripId=self.storage.save(request, plan, units))

    def _to_engine_request(self, data):
        return TripRequest(
            origin_city=data["origin"]["city"],
            origin_state=data["origin"]["stateCode"],
            destination_city=data["destination"]["city"],
            destination_state=data["destination"]["stateCode"],
            departuredatetime=data["departureDateTime"],
            loadweight=data["loadWeight"],
            drivingspeed=data["drivingSpeed"],
            checkpoint_distance_miles=data["checkpointIntervalMiles"],
            rules=self._to_driving_rules(data["drivingRules"]),
        )

    @staticmethod
    def _to_driving_rules(rules):
        return DrivingRules(
            breakinterval=rules["breakInterval"],
            breakduration=rules["breakDurationMinutes"],
            maxdailydrivinghours=rules["maxDailyDrivingHours"],
            dailyrestduration=rules["dailyRestDuration"],
            maxondutyhours=rules["maxOnDutyHours"],
            weeklydrivinglimit=rules["weeklyDrivingLimit"],
            weeklycycleperiod=rules["weeklyDrivingPeriodDays"],
            restartduration=rules["restartDuration"],
        )

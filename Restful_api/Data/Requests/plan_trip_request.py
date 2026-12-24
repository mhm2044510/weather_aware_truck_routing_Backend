from rest_framework import serializers

from .fields import PositiveDecimalField, StateCodeField


class PlaceRequest(serializers.Serializer):
    city = serializers.CharField(max_length=200)
    stateCode = StateCodeField()


class DrivingRulesRequest(serializers.Serializer):
    breakInterval = PositiveDecimalField(max_digits=8)  # driving hours
    breakDurationMinutes = serializers.IntegerField(min_value=0, max_value=2147483647)
    maxDailyDrivingHours = PositiveDecimalField(max_digits=5)
    dailyRestDuration = PositiveDecimalField(max_digits=5)  # hours
    maxOnDutyHours = PositiveDecimalField(max_digits=5)
    weeklyDrivingLimit = PositiveDecimalField(max_digits=5)  # hours
    weeklyDrivingPeriodDays = PositiveDecimalField(max_digits=5)
    restartDuration = PositiveDecimalField(max_digits=5)  # hours


class PlanTripRequest(serializers.Serializer):
    origin = PlaceRequest()
    destination = PlaceRequest()
    departureDateTime = serializers.DateTimeField()  # UTC when no offset is given
    loadWeight = PositiveDecimalField(max_digits=12)  # pounds
    drivingSpeed = PositiveDecimalField(max_digits=8)  # MPH
    checkpointIntervalMiles = PositiveDecimalField(max_digits=8)
    drivingRules = DrivingRulesRequest()

from rest_framework import serializers

from .fields import StateCodeField


class CitySearchRequest(serializers.Serializer):
    state = StateCodeField()
    search = serializers.CharField(max_length=100)

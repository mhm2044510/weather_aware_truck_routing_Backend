from rest_framework import serializers


class TripListRequest(serializers.Serializer):
    page = serializers.IntegerField(min_value=1, max_value=1000000, default=1)
    pageSize = serializers.IntegerField(min_value=1, max_value=100, default=20)

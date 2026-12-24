"""Field types shared by the request structures."""

from decimal import Decimal

from rest_framework import serializers

from ...us_states import US_STATES


class StateCodeField(serializers.CharField):
    """Two-letter US state code, returned in upper case."""

    def to_internal_value(self, data):
        code = super().to_internal_value(data).upper()
        if code not in US_STATES:
            raise serializers.ValidationError("Unknown US state code.")
        return code


class PositiveDecimalField(serializers.DecimalField):
    """Number above zero with two decimals, sized to fit its database column."""

    def __init__(self, max_digits, **options):
        super().__init__(
            max_digits=max_digits, decimal_places=2, min_value=Decimal("0.01"), **options
        )

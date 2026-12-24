"""Turns every API error into the same JSON structure.

    {"error": {"code": "...", "message": "...", "fields": {...}}}

fields is present only when request validation fails.
"""

import logging

from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler

from engine.services.external.geonames.service import LocationNotFoundError
from engine.services.external.http import ExternalServiceError
from engine.services.risk.rules import RiskRuleError

from ..Services.errors import InvalidTripError, MissingLookupError, TripNotFoundError

logger = logging.getLogger(__name__)

ERRORS = {
    InvalidTripError: (status.HTTP_400_BAD_REQUEST, "INVALID_TRIP"),
    LocationNotFoundError: (status.HTTP_400_BAD_REQUEST, "CITY_NOT_FOUND"),
    TripNotFoundError: (status.HTTP_404_NOT_FOUND, "TRIP_NOT_FOUND"),
    ExternalServiceError: (status.HTTP_502_BAD_GATEWAY, "PROVIDER_ERROR"),
    MissingLookupError: (status.HTTP_500_INTERNAL_SERVER_ERROR, "CONFIGURATION_ERROR"),
    RiskRuleError: (status.HTTP_500_INTERNAL_SERVER_ERROR, "CONFIGURATION_ERROR"),
}


def handle_error(error, context):
    if isinstance(error, ValidationError):
        message = "The request is not valid."
        return _response(400, "VALIDATION_ERROR", message, fields=error.detail)
    if type(error) in ERRORS:
        http_status, code = ERRORS[type(error)]
        if http_status >= 500:
            logger.error("%s: %s", code, error)
        return _response(http_status, code, str(error))
    return _framework_error(error, context)


def _framework_error(error, context):
    """Handle Django REST Framework errors, such as malformed JSON."""
    response = exception_handler(error, context)
    if response is not None and isinstance(error, APIException):
        response.data = _body(error.get_codes().upper(), str(error.detail))
    return response  # None lets Django report an unexpected error


def _response(http_status, code, message, **extra):
    return Response(_body(code, message, **extra), status=http_status)


def _body(code, message, **extra):
    return {"error": {"code": code, "message": message, **extra}}

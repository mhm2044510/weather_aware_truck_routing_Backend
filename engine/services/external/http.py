"""Shared HTTP helper for the external clients."""

import httpx
from django.conf import settings


class ExternalServiceError(Exception):
    """A provider could not be reached or returned an unusable response.

    status_code is the HTTP status when the provider answered with an error.
    """

    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


def get_json(provider, url, params, headers=None):
    """Send a GET request and return the decoded JSON body."""
    try:
        response = httpx.get(
            url,
            params=params,
            headers=headers,
            timeout=settings.EXTERNAL_API_TIMEOUT_SECONDS,
        )
    except httpx.TimeoutException as error:
        raise ExternalServiceError(f"{provider} did not respond in time.") from error
    except httpx.RequestError as error:
        raise ExternalServiceError(f"{provider} could not be reached.") from error

    try:
        data = response.json()
    except ValueError as error:
        raise ExternalServiceError(
            f"{provider} returned an invalid response (HTTP {response.status_code})."
        ) from error

    if not response.is_success:
        raise ExternalServiceError(
            f"{provider} returned HTTP {response.status_code}: {_error_detail(data)}",
            status_code=response.status_code,
        )
    return data


def _error_detail(data):
    if isinstance(data, dict):
        return data.get("message") or data.get("reason") or "no details"
    return "no details"

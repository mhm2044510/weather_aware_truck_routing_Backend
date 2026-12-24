"""GeoNames client: HTTP communication with the GeoNames API.

Responsibilities:
- Send city search requests, restricted to the United States.
- Support city and state-based search.
- Return the provider response to the integration layer.
- Handle HTTP errors, timeouts and invalid responses.

Must not generate routes, calculate distances, evaluate risks or access the
database.
"""

from django.conf import settings

from ..http import ExternalServiceError, get_json

PROVIDER = "GeoNames"


class GeoNamesClient:
    def __init__(self):
        self.base_url = settings.GEONAMES_BASE_URL.rstrip("/")
        self.username = settings.GEONAMES_USERNAME

    def search_by_prefix(self, text, state_code=None):
        """Find cities whose name starts with the given text."""
        return self._search({"name_startsWith": text}, state_code)

    def search_by_name(self, city, state_code):
        """Find cities known by exactly this name, alternate names included."""
        return self._search({"name_equals": city}, state_code)

    def _search(self, name_filter, state_code):
        if not self.username:
            raise ExternalServiceError("GEONAMES_USERNAME is empty in the .env file.")
        params = {
            **name_filter,
            "country": "US",
            "featureClass": "P",
            "orderby": "population",
            "maxRows": 20,
            "username": self.username,
        }
        if state_code:
            params["adminCode1"] = state_code.upper()
        data = get_json(PROVIDER, f"{self.base_url}/searchJSON", params)
        self._raise_for_error_body(data)
        return data

    @staticmethod
    def _raise_for_error_body(data):
        # GeoNames can report errors, such as a used-up quota, with HTTP 200.
        if not isinstance(data, dict) or "geonames" not in data:
            status = data.get("status", {}) if isinstance(data, dict) else {}
            detail = status.get("message", "unexpected response")
            raise ExternalServiceError(f"{PROVIDER} error: {detail}")

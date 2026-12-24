"""Errors raised by the API services. The endpoints turn them into responses."""


class InvalidTripError(Exception):
    """The Engine rejected the trip input."""


class TripNotFoundError(Exception):
    """No trip has the requested ID."""


class MissingLookupError(Exception):
    """A lookup record that saving a trip needs is not in the database."""

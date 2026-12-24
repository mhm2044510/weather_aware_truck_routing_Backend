"""Route service: route-related processing.

Responsibilities:
- Coordinate route retrieval through the OSRM integration layer.
- Receive normalized route data.
- Provide route information to the checkpoint processing layer.

Must not call external APIs directly, calculate weather risks or make final
route recommendations.
"""

from ..external.osrm.service import OSRMService


class RouteService:
    def __init__(self, osrm_service=None):
        self.osrm_service = osrm_service or OSRMService()

    def get_routes(self, origin, destination):
        """Return the available routes between two locations."""
        return self.osrm_service.get_routes(origin, destination)

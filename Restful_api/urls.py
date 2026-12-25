"""URL routes for the React frontend. config/urls.py adds the /api/ prefix."""

from django.urls import path

from .Endpoints.checkpoints import TripCheckpointsEndpoint
from .Endpoints.locations import CitiesEndpoint, StatesEndpoint
from .Endpoints.routes import TripRoutesEndpoint
from .Endpoints.trips import PlanTripEndpoint, TripDetailsEndpoint, TripListEndpoint
from .Endpoints.weather import TripWeatherEndpoint

urlpatterns = [
    path("locations/states/", StatesEndpoint.as_view()),
    path("locations/cities/", CitiesEndpoint.as_view()),
    path("trips/", TripListEndpoint.as_view()),
    path("trips/plan/", PlanTripEndpoint.as_view()),
    path("trips/<int:trip_id>/", TripDetailsEndpoint.as_view()),
    path("trips/<int:trip_id>/routes/", TripRoutesEndpoint.as_view()),
    path("trips/<int:trip_id>/checkpoints/", TripCheckpointsEndpoint.as_view()),
    path("trips/<int:trip_id>/weather/", TripWeatherEndpoint.as_view()),
]

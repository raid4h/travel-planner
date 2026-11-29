# =====================================================================
# File: trips/urls.py
# Purpose: The web addresses (URLs) that belong to the trips app.
#          config/urls.py includes this file.
# Contains:
#   Web pages (HTML):
#   /trips/                    -> My Trips list      (trips:list)
#   /trips/new/                -> create a trip      (trips:create)
#   /trips/<id>/               -> trip details       (trips:detail)
#   /trips/<id>/edit/          -> edit a trip        (trips:edit)
#   /trips/<id>/delete/        -> delete (confirm)   (trips:delete)
#   /trips/<id>/archive/       -> archive/restore    (trips:archive)
#   /trips/ai-fill/            -> "Fill with AI" (JSON) (trips:ai_fill)
#   JSON API (see trips/api_views.py):
#   /api/trips/                -> list / create      (trips:trip-list)
#   /api/trips/<id>/           -> read/update/delete (trips:trip-detail)
#   /api/trips/<id>/archive/   -> archive            (trips:trip-archive)
#   /api/trips/<id>/unarchive/ -> restore            (trips:trip-unarchive)
# =====================================================================

from django.urls import include, path
from rest_framework.routers import SimpleRouter

from . import ai_views, api_views, views

app_name = "trips"

# The router builds the /api/trips/... addresses from TripViewSet.
router = SimpleRouter()
router.register("api/trips", api_views.TripViewSet, basename="trip")

urlpatterns = [
    path("trips/", views.TripListView.as_view(), name="list"),
    path("trips/new/", views.TripCreateView.as_view(), name="create"),
    path("trips/ai-fill/", ai_views.ai_fill, name="ai_fill"),
    path("trips/<int:pk>/", views.TripDetailView.as_view(), name="detail"),
    path("trips/<int:pk>/edit/", views.TripUpdateView.as_view(), name="edit"),
    path("trips/<int:pk>/delete/", views.TripDeleteView.as_view(), name="delete"),
    path("trips/<int:pk>/archive/", views.toggle_archive, name="archive"),
    path("", include(router.urls)),
]
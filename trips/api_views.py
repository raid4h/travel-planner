# =====================================================================
# File: trips/api_views.py
# Purpose: The JSON API for trips (Django REST Framework). Other parts
#          of the app (and any JavaScript) use these instead of the
#          HTML pages.
# Contains:
#   - TripViewSet: one class that provides all of these:
#       GET    /api/trips/                -> list your trips
#                                            (?filter=upcoming|ongoing|
#                                             completed|archived|all and
#                                             ?q=search text)
#       POST   /api/trips/                -> create a trip
#       GET    /api/trips/<id>/           -> one trip
#       PUT    /api/trips/<id>/           -> replace all fields
#       PATCH  /api/trips/<id>/           -> change some fields
#       DELETE /api/trips/<id>/           -> delete
#       POST   /api/trips/<id>/archive/   -> archive
#       POST   /api/trips/<id>/unarchive/ -> restore
#     Only logged-in users can use it, and only on their OWN trips
#     (someone else's trip answers 404 "not found").
# =====================================================================

from django.db.models import Q
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Trip
from .permissions import IsTripOwner
from .serializers import TripSerializer


class TripViewSet(viewsets.ModelViewSet):
    serializer_class = TripSerializer
    # Same login as the website (the browser session cookie).
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsTripOwner]

    def get_queryset(self):
        """Only this user's trips, optionally filtered like the web page."""
        trips = Trip.objects.filter(owner=self.request.user)

        # Filters only apply to the list. Detail/update/delete/archive
        # must always be able to find the trip, archived or not.
        if self.action != "list":
            return trips

        today = timezone.localdate()
        current = self.request.query_params.get("filter", "all")
        search = self.request.query_params.get("q", "").strip()

        if current == "archived":
            trips = trips.filter(is_archived=True)
        elif current == "all":
            trips = trips.filter(is_archived=False)
        else:
            trips = trips.filter(is_archived=False)
            if current == "upcoming":
                trips = trips.filter(start_date__gt=today)
            elif current == "ongoing":
                trips = trips.filter(start_date__lte=today, end_date__gte=today)
            elif current == "completed":
                trips = trips.filter(end_date__lt=today)

        if search:
            trips = trips.filter(
                Q(title__icontains=search)
                | Q(destination__icontains=search)
                | Q(country__icontains=search)
            )
        return trips

    def perform_create(self, serializer):
        # The owner is always the logged-in user, never taken from the JSON.
        serializer.save(owner=self.request.user)

    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        return self._set_archived(True)

    @action(detail=True, methods=["post"])
    def unarchive(self, request, pk=None):
        return self._set_archived(False)

    def _set_archived(self, value):
        trip = self.get_object()
        trip.is_archived = value
        trip.save(update_fields=["is_archived", "updated_at"])
        return Response(self.get_serializer(trip).data)
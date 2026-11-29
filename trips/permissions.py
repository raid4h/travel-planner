# =====================================================================
# File: trips/permissions.py
# Purpose: Access rules for the trips API (Django REST Framework).
# Contains:
#   - IsTripOwner: only the person who owns a trip may read, change or
#     delete it. Used together with IsAuthenticated (logged in) in
#     trips/api_views.py.
# =====================================================================

from rest_framework.permissions import BasePermission


class IsTripOwner(BasePermission):
    """Object-level rule: the trip's owner is the logged-in user."""

    message = "You do not have permission to access this trip."

    def has_object_permission(self, request, view, obj):
        return obj.owner_id == request.user.id
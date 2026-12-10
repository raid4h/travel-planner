"""
destinations/views.py   (Raidah)

"Normal" Django views: they return finished HTML pages.
The JSON endpoints (search, save, weather) are in api_views.py.
"""
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie

from trips.models import Trip   # Nafisa's model. We only READ it, we never edit it.

# Pages that belong to Member 1. If their URLs are different, change ONLY these two lines.
TRIPS_URL = '/trips/'             # the "My Trips" list page
TRIP_DETAIL_URL = '/trips/{id}/'  # one trip's page; {id} is replaced by the trip's id

# Address of Marium's "list itinerary stops" API, e.g. '/api/itinerary/items/'.
# Leave it empty until that endpoint exists. map.js expects each stop to look like:
# {title, day, order, latitude, longitude, start_time, category}
ITINERARY_STOPS_URL = '/api/destinations/itinerary-stops/?trip={trip_id}'


# @login_required: a visitor who is not logged in is sent to M1's login page.
# @ensure_csrf_cookie: Django sends a "csrftoken" cookie with this page. Our JavaScript
# sends it back on POST/DELETE requests, which proves they come from our own page.
@login_required
@ensure_csrf_cookie
def destination_page(request):
    # /destinations/         -> standalone mode: explore and save places, no trip
    # /destinations/?trip=3  -> saves are attached to trip 3
    trip = None
    trip_id = request.GET.get('trip', '')
    if trip_id.isdigit():
        # owner=request.user: only your own trips. Someone else's trip gives a 404.
        trip = get_object_or_404(Trip, pk=trip_id, owner=request.user)

    return render(request, 'destinations/search.html', {
        'trip': trip,                                   # None when there is no trip
        'trip_id': trip.pk if trip else '',             # read by destinations.js
        'trips_url': TRIPS_URL,
        'trip_url': TRIP_DETAIL_URL.format(id=trip.pk) if trip else '',
        'stops_url': ITINERARY_STOPS_URL.format(trip_id=trip.pk) if trip else '',
    })
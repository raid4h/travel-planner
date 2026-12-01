from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from trips.models import Trip


@login_required
def planner_page(request):
    trips = Trip.objects.filter(
        owner=request.user,
        is_archived=False,
    )
    return render(request, "itinerary/planner.html", {"trips": trips})

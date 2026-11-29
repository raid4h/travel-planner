"""
destinations/api_views.py   (Raidah)

The REST API (Django REST Framework). Each method below answers one kind of
request from our JavaScript and replies with JSON:

  GET    /api/destinations/               -> list my destinations (?trip=3 to filter)
  POST   /api/destinations/               -> save a destination
  DELETE /api/destinations/<id>/          -> remove a destination
  GET    /api/destinations/search/?q=...  -> look up a place name (nothing is saved)
  GET    /api/destinations/<id>/weather/  -> 7-day forecast (cached)
"""
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Destination
from .serializers import DestinationSerializer, WeatherSerializer
from .services.geocoding import search_places, GeocodingError
from .services.weather import get_forecast, WeatherError


class DestinationViewSet(viewsets.ModelViewSet):
    # ModelViewSet gives us list / create / retrieve / update / delete for free.
    serializer_class = DestinationSerializer
    # Only logged-in users can use any of these endpoints.
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        # SECURITY: only destinations saved by the logged-in user.
        # Delete, retrieve and weather all use this too, so someone else's destination
        # simply does not exist for you (404).
        queryset = Destination.objects.filter(owner=self.request.user).order_by('-created_at')

        # /api/destinations/?trip=3 -> only the destinations linked to trip 3.
        # isdigit() stops junk such as ?trip=abc from crashing the query.
        trip_id = self.request.query_params.get('trip')
        if trip_id and trip_id.isdigit():
            queryset = queryset.filter(trip_id=trip_id)
        return queryset

    def perform_create(self, serializer):
        # Runs when a destination is saved. The owner is NEVER taken from the browser;
        # we set it from the logged-in user so nobody can save things as someone else.
        serializer.save(owner=self.request.user)

    # Extra endpoint: /api/destinations/search/?q=Tokyo
    @action(detail=False, methods=['get'])
    def search(self, request):
        q = request.query_params.get('q', '').strip()
        if len(q) < 2:
            return Response({'detail': 'Enter at least 2 characters.'}, status=400)
        try:
            # services/geocoding.py asks OpenStreetMap (Nominatim) for coordinates.
            return Response(search_places(q))
        except GeocodingError as exc:
            return Response({'detail': str(exc)}, status=502)

    # Extra endpoint: /api/destinations/<id>/weather/
    @action(detail=True, methods=['get'])
    def weather(self, request, pk=None):
        destination = self.get_object()   # 404 if it is not the user's destination
        try:
            # services/weather.py returns cached data, or asks Open-Meteo.
            forecast = get_forecast(destination)
        except WeatherError as exc:
            return Response({'detail': str(exc)}, status=502)
        return Response(WeatherSerializer(forecast, many=True).data)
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
from trips.models import Trip  # needed to read the trip's budget
from .services.hotels import HotelError, search_hotels  # our new hotel search
from rest_framework.permissions import IsAuthenticated
from rest_framework.viewsets import ModelViewSet
from .models import SavedHotel
from .serializers import SavedHotelSerializer
from itinerary.models import AIPlan                      # Mariam's table (we only READ it)
from .services.itinerary_stops import build_stops        # turns her rows into map stops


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

    # GET /api/destinations/hotels/?lat=35.68&lon=139.69&trip=3
    # Finds hotels near a point. If trip=<id> belongs to the logged-in user and has a
    # budget, only hotels whose estimated price fits that budget are returned.
    # detail=False because it is not about ONE saved destination: any searched place works.
    @action(detail=False, methods=['get'])
    def hotels(self, request):
        # lat and lon must be valid coordinates.
        try:
            lat = float(request.query_params.get('lat', ''))
            lon = float(request.query_params.get('lon', ''))
        except ValueError:
            return Response({'detail': 'lat and lon must be numbers.'}, status=400)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return Response({'detail': 'lat or lon is out of range.'}, status=400)

        # Only the user's OWN trips are used for the budget (owner=request.user), so
        # nobody can read another user's budget by guessing a trip id.
        trip = None
        trip_id = request.query_params.get('trip', '')
        if trip_id.isdigit():
            trip = Trip.objects.filter(pk=trip_id, owner=request.user).first()

        try:
            return Response(search_hotels(lat, lon, trip))
        except HotelError as error:
            return Response({'detail': str(error)}, status=502)  # 502 = the outside service failed


    # GET /api/destinations/itinerary-stops/?trip=3
    # Returns the stops of the trip's newest AI itinerary, ready for the map.
    @action(detail=False, methods=['get'], url_path='itinerary-stops')
    def itinerary_stops(self, request):
        trip_id = request.query_params.get('trip', '')
        if not trip_id.isdigit():
            return Response({'detail': 'trip is required.'}, status=400)
 
        # Only the user's OWN trips: nobody can read another user's itinerary.
        trip = Trip.objects.filter(pk=trip_id, owner=request.user).first()
        if trip is None:
            return Response({'detail': 'Trip not found.'}, status=404)
 
        # A trip can have several AI plans (one per "Generate"); use the newest one.
        plan = AIPlan.objects.filter(trip=trip).order_by('-created_at', '-id').first()
        if plan is None:
            return Response([])  # no itinerary yet: an empty list, not an error
 
        # plan.items is already sorted by day_number, order (Mariam's Meta.ordering).
        return Response(build_stops(plan.items.all(), trip))
 

class SavedHotelViewSet(ModelViewSet):
    """
    /api/saved-hotels/         GET = list the user's saved hotels, POST = save one
    /api/saved-hotels/<id>/    DELETE = remove one
    """
    serializer_class = SavedHotelSerializer
    permission_classes = [IsAuthenticated]          # must be logged in
    http_method_names = ['get', 'post', 'delete', 'head', 'options']  # no editing needed
 
    def get_queryset(self):
        # Users only ever see THEIR OWN saved hotels.
        queryset = SavedHotel.objects.filter(owner=self.request.user)
        trip_id = self.request.query_params.get('trip', '')
        if trip_id.isdigit():  # ?trip=3 -> only the hotels saved for that trip
            queryset = queryset.filter(trip_id=trip_id)
        return queryset
 
    def perform_create(self, serializer):
        # The owner is NOT taken from the browser; we always use the logged-in user.
        serializer.save(owner=self.request.user)
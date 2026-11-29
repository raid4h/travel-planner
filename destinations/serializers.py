"""
destinations/serializers.py   (Raidah)

A serializer converts a database row to JSON (to send to the browser) and
incoming JSON back into a row (after checking it is valid).
"""
from rest_framework import serializers

from trips.models import Trip   # Nafisa's model (read only)
from .models import Destination, WeatherCache


class DestinationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Destination
        # "trip" is the id of the Trip this destination belongs to.
        fields = ['id', 'trip', 'name', 'country', 'latitude', 'longitude', 'created_at']
        read_only_fields = ['id', 'created_at']

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get('request')
        if request is not None and request.user.is_authenticated:
            # SECURITY: the only trips a user may attach a destination to are their own.
            # Any other trip id is rejected as "object does not exist", so nobody can
            # add destinations to someone else's trip or discover which trip ids exist.
            fields['trip'].queryset = Trip.objects.filter(owner=request.user)
        return fields


class WeatherSerializer(serializers.ModelSerializer):
    class Meta:
        model = WeatherCache
        fields = ['forecast_date', 'temp_max', 'temp_min', 'condition', 'rain_probability', 'fetched_at']
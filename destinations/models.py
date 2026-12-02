from django.db import models
from django.conf import settings

class Destination(models.Model):
    # WHO saved this place. Every destination belongs to a user, so people can explore
    # and save places even before they create a trip.
    # (null=True only so rows saved before this change stay valid; they are hidden.)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='saved_destinations', null=True, blank=True,
    )

    # OPTIONAL link to one of Nafisa's trips. 'trips.Trip' is a text reference, so we
    # never edit their file. CASCADE: deleting a trip deletes the destinations linked to it.
    trip = models.ForeignKey(
        'trips.Trip', on_delete=models.CASCADE,
        related_name='destinations', null=True, blank=True,
    )
    name = models.CharField(max_length=200)
    country = models.CharField(max_length=100, blank=True)
    latitude = models.FloatField()
    longitude = models.FloatField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name}, {self.country}"


class WeatherCache(models.Model):
    destination = models.ForeignKey(Destination, on_delete=models.CASCADE, related_name='weather')
    forecast_date = models.DateField()
    temp_max = models.FloatField()
    temp_min = models.FloatField()
    condition = models.CharField(max_length=100)
    rain_probability = models.IntegerField(null=True, blank=True)
    fetched_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('destination', 'forecast_date')
        ordering = ['forecast_date']

    def __str__(self):
        return f"{self.destination.name} {self.forecast_date}"

class SavedHotel(models.Model):
    """A hotel the user saved from the hotel recommendations."""
    # Who saved it. CASCADE = if the user is deleted, their saved hotels go too.
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name='saved_hotels')
    # Optional trip (same idea as Destination.trip): null = saved without a trip.
    trip = models.ForeignKey('trips.Trip', on_delete=models.CASCADE,
                             related_name='saved_hotels', null=True, blank=True)
    # OpenStreetMap's id for the place, like "node/123456". Used to avoid saving it twice.
    osm_id = models.CharField(max_length=40)
    name = models.CharField(max_length=200)
    stars = models.PositiveSmallIntegerField(null=True, blank=True)
    address = models.CharField(max_length=255, blank=True)
    website = models.URLField(max_length=1000, blank=True)   # the hotel's own site (may be empty)
    maps_url = models.URLField(max_length=1000, blank=True)  # fallback link: Google Maps search
    latitude = models.FloatField()
    longitude = models.FloatField()
    # The ESTIMATED nightly price at the time of saving, and its currency.
    price_per_night = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default='USD')
    created_at = models.DateTimeField(auto_now_add=True)
 
    class Meta:
        ordering = ['-created_at']  # newest first
 
    def __str__(self):
        return self.name
# =====================================================================
# File: trips/serializers.py
# Purpose: Converts a Trip to JSON (for the API) and checks incoming
#          JSON before it is saved. "Serializer" = translator between
#          Python objects and JSON.
# Contains:
#   - TripSerializer: all trip fields. Read-only extras: id, owner,
#     status, duration_days, created_at, updated_at. The owner is never
#     taken from the JSON - the API view sets it to the logged-in user.
#     Validation reuses Trip.clean() from models.py, so the API enforces
#     exactly the same rules as the web form (end date after start date,
#     max 15 interests, 3-letter currency, ...).
# =====================================================================

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import Trip

# Fields that Trip.clean() looks at.
CLEANED_FIELDS = ("start_date", "end_date", "interests", "currency")


class TripSerializer(serializers.ModelSerializer):
    # A list of text tags, e.g. ["Food", "Museums"].
    interests = serializers.ListField(
        child=serializers.CharField(max_length=Trip.MAX_INTEREST_LENGTH),
        required=False,
    )
    # Calculated by the model, never sent by the client.
    status = serializers.CharField(read_only=True)
    duration_days = serializers.IntegerField(read_only=True)

    class Meta:
        model = Trip
        fields = [
            "id",
            "owner",
            "title",
            "destination",
            "country",
            "start_date",
            "end_date",
            "duration_days",
            "status",
            "travelers",
            "travel_style",
            "interests",
            "budget",
            "currency",
            "notes",
            "is_archived",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "owner", "created_at", "updated_at"]

    def validate(self, attrs):
        """Run the model's own checks (Trip.clean) on the combined data."""
        # For a partial update (PATCH), fill the gaps from the saved trip.
        values = {}
        if self.instance is not None:
            values = {name: getattr(self.instance, name) for name in CLEANED_FIELDS}
        values.update({name: attrs[name] for name in CLEANED_FIELDS if name in attrs})

        trip = Trip(**values)
        try:
            trip.clean()
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.message_dict)

        # Keep the tidied-up versions (trimmed tags, upper-case currency).
        if "interests" in attrs:
            attrs["interests"] = trip.interests
        if "currency" in attrs:
            attrs["currency"] = trip.currency
        return attrs
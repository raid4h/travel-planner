from rest_framework import serializers
from .models import AIPlan, ItineraryItem


class ItineraryItemSerializer(serializers.ModelSerializer):

    class Meta:
        model = ItineraryItem

        fields = [
            "id",
            "day_number",
            "title",
            "description",
            "location",
            "time_block",
            "estimated_cost",
            "order",
        ]

        read_only_fields = [
            "id",
            "day_number",
            "order",
        ]


class AIPlanSerializer(serializers.ModelSerializer):

    items = ItineraryItemSerializer(
        many=True,
        read_only=True
    )

    class Meta:
        model = AIPlan
        fields = "__all__"

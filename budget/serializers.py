from decimal import Decimal

from rest_framework import serializers

from .models import AIBudgetProposal, Expense

MAX_MONETARY_AMOUNT = Decimal("9999999999.99")


class ExpenseSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(
        source="get_category_display", read_only=True
    )

    class Meta:
        model = Expense
        fields = [
            "id",
            "trip",
            "itinerary_item",
            "title",
            "category",
            "category_display",
            "amount",
            "date",
            "notes",
            "is_ai_generated",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "itinerary_item",
            "category_display",
            "is_ai_generated",
            "created_at",
            "updated_at",
        ]

    def validate_amount(self, value):
        if value <= Decimal("0.00"):
            raise serializers.ValidationError("Amount must be greater than zero.")
        if value > MAX_MONETARY_AMOUNT:
            raise serializers.ValidationError("Amount exceeds the maximum allowed limit.")
        return value

    def validate_title(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Title cannot be blank.")
        return cleaned

    def validate_notes(self, value):
        cleaned = (value or "").strip()
        if len(cleaned) > 1000:
            raise serializers.ValidationError("Notes must be 1000 characters or fewer.")
        return cleaned

    def validate(self, attrs):
        trip = attrs.get("trip") or (self.instance.trip if self.instance else None)
        exp_date = attrs.get("date") or (self.instance.date if self.instance else None)
        if trip is not None and exp_date is not None:
            if exp_date < trip.start_date or exp_date > trip.end_date:
                raise serializers.ValidationError(
                    {
                        "date": (
                            f"Expense date must be within the trip dates "
                            f"({trip.start_date} to {trip.end_date})."
                        )
                    }
                )
        return attrs


class TripBudgetUpdateSerializer(serializers.Serializer):
    budget = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.00"),
        max_value=MAX_MONETARY_AMOUNT,
    )


class AIBudgetProposalSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIBudgetProposal
        fields = [
            "id",
            "trip",
            "currency",
            "recommended_total_budget",
            "proposed_items_total",
            "summary",
            "categories",
            "proposed_expenses",
            "is_applied",
            "applied_at",
            "created_at",
        ]
        read_only_fields = fields



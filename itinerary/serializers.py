from decimal import Decimal, InvalidOperation

from rest_framework import serializers

from budget.models import AIBudgetProposal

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
            "activity_type",
            "estimated_cost",
            "order",
        ]

        read_only_fields = [
            "id",
            "day_number",
            "order",
        ]

    def validate(self, attrs):
        instance = self.instance

        if instance is None:
            return attrs

        activity_type = attrs.get(
            "activity_type",
            instance.activity_type,
        )

        estimated_cost = attrs.get(
            "estimated_cost",
            instance.estimated_cost,
        )

        try:
            estimated_cost = Decimal(str(estimated_cost))
        except (InvalidOperation, TypeError, ValueError):
            raise serializers.ValidationError({
                "estimated_cost": "Enter a valid cost."
            })

        if not estimated_cost.is_finite() or estimated_cost < 0:
            raise serializers.ValidationError({
                "estimated_cost": "Cost must be a non-negative number."
            })

        activity_types = {"activity", "sightseeing"}

        # Only activity and sightseeing use this budget.
        if activity_type not in activity_types:
            return attrs

        trip = instance.ai_plan.trip

        proposal = (
            AIBudgetProposal.objects
            .filter(trip=trip)
            .first()
        )

        if not proposal:
            raise serializers.ValidationError({
                "estimated_cost": (
                    "Please generate an AI Budget Proposal first."
                )
            })

        if (
            (proposal.currency or "").upper()
            != (trip.currency or "").upper()
        ):
            raise serializers.ValidationError({
                "estimated_cost": (
                    "Budget proposal currency does not match "
                    "trip currency."
                )
            })

        recommended = None

        for category in proposal.categories or []:
            if category.get("category") == "activities":
                try:
                    recommended = Decimal(
                        str(category.get("estimated_amount", "0"))
                    )
                except (InvalidOperation, TypeError, ValueError):
                    recommended = None

                break

        if recommended is None or not recommended.is_finite() or recommended <= 0:
            raise serializers.ValidationError({
                "estimated_cost": (
                    "No valid Activities budget was found."
                )
            })

        other_activity_items = instance.ai_plan.items.filter(
            activity_type__in=["activity", "sightseeing"]
        ).exclude(pk=instance.pk)

        other_total = sum(
            (
                item.estimated_cost
                for item in other_activity_items
            ),
            Decimal("0.00"),
        )

        new_total = other_total + estimated_cost

        if new_total > recommended:
            remaining = recommended - other_total

            raise serializers.ValidationError({
                "estimated_cost": (
                    f"This cost exceeds the Activities budget. "
                    f"Maximum allowed cost for this activity is "
                    f"{max(remaining, Decimal('0.00'))} "
                    f"{trip.currency}."
                )
            })

        return attrs


class AIPlanSerializer(serializers.ModelSerializer):

    items = ItineraryItemSerializer(
        many=True,
        read_only=True,
    )

    activities_budget = serializers.SerializerMethodField()

    class Meta:
        model = AIPlan

        fields = [
            "id",
            "trip",
            "status",
            "created_at",
            "updated_at",
            "items",
            "activities_budget",
        ]

    def get_activities_budget(self, obj):

        trip = obj.trip

        proposal = (
            AIBudgetProposal.objects
            .filter(trip=trip)
            .first()
        )

        if not proposal:
            return None

        if (
            (proposal.currency or "").upper()
            != (trip.currency or "").upper()
        ):
            return None

        recommended = None

        for category in proposal.categories or []:
            if category.get("category") == "activities":
                try:
                    recommended = Decimal(
                        str(category.get("estimated_amount", "0"))
                    )
                except (InvalidOperation, TypeError, ValueError):
                    recommended = None

                break

        if recommended is None or not recommended.is_finite() or recommended <= 0:
            return None

        activity_items = obj.items.filter(
            activity_type__in=["activity", "sightseeing"]
        )

        estimated = sum(
            (
                item.estimated_cost
                for item in activity_items
            ),
            Decimal("0.00"),
        )

        remaining = recommended - estimated

        percentage_used = round(
            float((estimated / recommended) * 100),
            1,
        )

        return {
            "currency": trip.currency,
            "recommended": str(recommended),
            "estimated": str(estimated),
            "remaining": str(remaining),
            "percentage_used": percentage_used,
        }

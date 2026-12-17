import logging
from decimal import Decimal

from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from trips.models import Trip

from .ai.services import (
    generate_and_save_itinerary,
    get_recommended_activities_budget,
)
from .models import AIPlan, ItineraryItem
from .serializers import AIPlanSerializer, ItineraryItemSerializer


logger = logging.getLogger(__name__)


def build_activities_budget_summary(ai_plan, trip):
    recommended_budget = get_recommended_activities_budget(trip)

    activity_items = ai_plan.items.filter(
        activity_type__in=["activity", "sightseeing"]
    )

    estimated_cost = sum(
        (item.estimated_cost for item in activity_items),
        Decimal("0.00"),
    )

    remaining_budget = recommended_budget - estimated_cost

    percentage_used = (
        round(float((estimated_cost / recommended_budget) * 100), 1)
        if recommended_budget > 0
        else 0
    )

    return {
        "currency": trip.currency,
        "recommended": str(recommended_budget),
        "estimated": str(estimated_cost),
        "remaining": str(remaining_budget),
        "percentage_used": percentage_used,
    }


# 1. LIST SAVED ITINERARIES

class AIPlanListCreateView(generics.ListAPIView):
    serializer_class = AIPlanSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = AIPlan.objects.filter(
            trip__owner=self.request.user
        ).prefetch_related("items")

        trip_id = self.request.query_params.get("trip_id")

        if trip_id:
            queryset = queryset.filter(trip_id=trip_id)

        return queryset.order_by("-created_at")


# 2. RETRIEVE SINGLE ITINERARY

class AIPlanDetailView(generics.RetrieveAPIView):
    serializer_class = AIPlanSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return AIPlan.objects.filter(
            trip__owner=self.request.user
        ).prefetch_related("items")


# 3. GENERATE AI ITINERARY

class GenerateItineraryView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        trip_id = request.data.get("trip_id")

        if not trip_id:
            return Response(
                {"error": "trip_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        trip = get_object_or_404(
            Trip,
            pk=trip_id,
            owner=request.user,
        )

        try:
            ai_plan = generate_and_save_itinerary(trip)

            activities_budget = build_activities_budget_summary(
                ai_plan,
                trip,
            )

            return Response(
                {
                    "message": "Itinerary generated and saved successfully.",
                    "plan": AIPlanSerializer(ai_plan).data,
                    "activities_budget": activities_budget,
                },
                status=status.HTTP_201_CREATED,
            )

        except ValueError as exc:
            logger.warning(
                "Itinerary generation failed for trip %s: %s",
                trip.pk,
                exc,
            )

            return Response(
                {"error": str(exc)},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        except Exception:
            logger.exception(
                "Unexpected itinerary generation error for trip %s",
                trip.pk,
            )

            return Response(
                {
                    "error": (
                        "Something went wrong while generating "
                        "the itinerary. Check the Django terminal."
                    )
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


# 4. UPDATE ACTIVITY

class UpdateItineraryItemView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def put(self, request, pk):
        item = get_object_or_404(
            ItineraryItem,
            pk=pk,
            ai_plan__trip__owner=request.user,
        )

        serializer = ItineraryItemSerializer(
            item,
            data=request.data,
            partial=True,
        )

        serializer.is_valid(raise_exception=True)
        serializer.save()

        budget_summary = build_activities_budget_summary(
            item.ai_plan,
            item.ai_plan.trip,
        )

        return Response(
            {
                "message": "Activity updated successfully.",
                "activity": ItineraryItemSerializer(item).data,
                "activities_budget": budget_summary,
            },
            status=status.HTTP_200_OK,
        )


# 5. REORDER ACTIVITIES

class ReorderItineraryItemsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        items_data = request.data.get("items")

        if not isinstance(items_data, list) or not items_data:
            return Response(
                {"error": "items must be a non-empty list."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ids = []
        order_by_id = {}

        for item_data in items_data:
            if not isinstance(item_data, dict):
                return Response(
                    {"error": "Each item must be an object."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            item_id = item_data.get("id")
            new_order = item_data.get("order")

            if (
                item_id is None
                or isinstance(new_order, bool)
                or not isinstance(new_order, int)
                or new_order < 0
            ):
                return Response(
                    {
                        "error": (
                            "Each item needs an id and "
                            "a non-negative integer order."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if item_id in order_by_id:
                return Response(
                    {"error": "Duplicate item IDs are not allowed."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            ids.append(item_id)
            order_by_id[item_id] = new_order

        with transaction.atomic():
            found_items = list(
                ItineraryItem.objects.select_for_update().filter(
                    pk__in=ids,
                    ai_plan__trip__owner=request.user,
                )
            )

            if len(found_items) != len(ids):
                return Response(
                    {
                        "error": (
                            "One or more activities were not found "
                            "or are not yours."
                        )
                    },
                    status=status.HTTP_404_NOT_FOUND,
                )

            plan_ids = {item.ai_plan_id for item in found_items}
            day_numbers = {item.day_number for item in found_items}

            if len(plan_ids) != 1:
                return Response(
                    {
                        "error": (
                            "Activities must belong to "
                            "the same itinerary."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if len(day_numbers) != 1:
                return Response(
                    {
                        "error": (
                            "Activities must belong to "
                            "the same day."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            for item in found_items:
                item.order = order_by_id[item.pk]

            ItineraryItem.objects.bulk_update(
                found_items,
                ["order"],
            )

        found_items.sort(
            key=lambda item: order_by_id[item.pk]
        )

        return Response(
            {
                "message": "Activities reordered successfully.",
                "items": ItineraryItemSerializer(
                    found_items,
                    many=True,
                ).data,
            },
            status=status.HTTP_200_OK,
        )

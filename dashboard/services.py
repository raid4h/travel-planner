from decimal import Decimal

from django.db.models import Count, Sum
from django.db.models.functions import Coalesce

from budget.models import Expense
from budget.services import CATEGORY_COLORS, convert_to_usd, get_usd_rate
from destinations.models import Destination
from itinerary.models import AIPlan
from trips.models import Trip


def get_itinerary_status(trip):
    """Inspects Trip.ai_plans directly to report itinerary generation status."""
    plans = list(trip.ai_plans.all())
    if not plans:
        return {
            "has_itinerary": False,
            "count": 0,
            "label": "Not Generated",
        }

    generated_count = sum(
        1 for plan in plans if plan.status == AIPlan.Status.GENERATED
    )
    if generated_count > 0:
        return {
            "has_itinerary": True,
            "count": generated_count,
            "label": "AI Plan Ready",
        }

    return {
        "has_itinerary": False,
        "count": len(plans),
        "label": "Draft",
    }


def _enrich_trip(trip):
    budget = trip.budget or Decimal("0.00")
    spent = trip.spent_total or Decimal("0.00")
    remaining = budget - spent
    is_over = remaining < Decimal("0.00")
    if budget > Decimal("0.00"):
        raw_pct = float((spent / budget) * Decimal("100"))
        percent_used = round(raw_pct, 1)
        bar_width = min(max(raw_pct, 0.0), 100.0)
    else:
        percent_used = 100.0 if spent > Decimal("0.00") else 0.0
        bar_width = 100.0 if spent > Decimal("0.00") else 0.0

    currency = (trip.currency or "USD").strip().upper()
    budget_usd = convert_to_usd(budget, currency)
    spent_usd = convert_to_usd(spent, currency)
    itinerary_info = get_itinerary_status(trip)
    return {
        "trip": trip,
        "id": trip.id,
        "title": trip.title,
        "destination": trip.destination,
        "country": trip.country,
        "start_date": trip.start_date,
        "end_date": trip.end_date,
        "duration_days": trip.duration_days,
        "travelers": trip.travelers,
        "travel_style_display": trip.get_travel_style_display(),
        "status": trip.status,
        "currency": currency,
        "budget": budget,
        "spent": spent,
        "remaining": remaining,
        "remaining_abs": abs(remaining),
        "budget_usd": budget_usd,
        "spent_usd": spent_usd,
        "is_over_budget": is_over,
        "percent_used": percent_used,
        "progress_bar_width": round(bar_width, 1),
        "expense_count": trip.expense_count,
        "itinerary_status": itinerary_info,
    }


def get_dashboard_destinations(user):
    """Returns saved destinations owned by the user, prioritizing active trips."""
    qs = (
        Destination.objects.filter(owner=user)
        .select_related("trip")
        .order_by("-created_at", "-id")
    )
    status_priority = {"ongoing": 0, "upcoming": 1, "completed": 2}
    ranked = []
    for idx, dest in enumerate(qs):
        trip = dest.trip if (dest.trip_id and not dest.trip.is_archived) else None
        priority = status_priority.get(trip.status, 3) if trip else 3
        loc = f"{dest.name}, {dest.country}" if dest.country else dest.name
        label = f"{loc} — {trip.title}" if trip else loc
        ranked.append(
            (
                priority,
                idx,
                {
                    "id": dest.id,
                    "name": dest.name,
                    "country": dest.country,
                    "trip_id": trip.id if trip else None,
                    "trip_title": trip.title if trip else "",
                    "label": label,
                },
            )
        )
    ranked.sort(key=lambda item: (item[0], item[1]))
    return [item for _, _, item in ranked]


def get_dashboard_overview(user, trip_id=None):
    """Aggregates upcoming/current trips, budget totals, and recent expenses."""
    trips_qs = (
        Trip.objects.filter(owner=user, is_archived=False)
        .annotate(
            spent_total=Coalesce(Sum("expenses__amount"), Decimal("0.00")),
            expense_count=Count("expenses"),
        )
        .prefetch_related("ai_plans")
        .order_by("start_date")
    )

    ongoing_trips = []
    upcoming_trips = []
    completed_trips = []

    total_budget = Decimal("0.00")
    total_spent = Decimal("0.00")
    currencies_seen = []

    all_enriched = []
    for trip in trips_qs:
        item = _enrich_trip(trip)
        all_enriched.append(item)
        if trip_id is None or trip.id == trip_id:
            total_budget += item["budget_usd"]
            total_spent += item["spent_usd"]
            if item["currency"] not in currencies_seen:
                currencies_seen.append(item["currency"])

        if item["status"] == "ongoing":
            ongoing_trips.append(item)
        elif item["status"] == "upcoming":
            upcoming_trips.append(item)
        else:
            completed_trips.append(item)

    total_remaining = total_budget - total_spent
    is_over_budget = total_remaining < Decimal("0.00")
    if total_budget > Decimal("0.00"):
        raw_pct = float((total_spent / total_budget) * Decimal("100"))
        spent_percent = round(raw_pct, 1)
        spent_bar_width = round(min(max(raw_pct, 0.0), 100.0), 1)
    else:
        spent_percent = 100.0 if total_spent > Decimal("0.00") else 0.0
        spent_bar_width = 100.0 if total_spent > Decimal("0.00") else 0.0

    bdt_rate = get_usd_rate("BDT")
    total_budget_bdt = (total_budget * bdt_rate).quantize(Decimal("0.01"))
    total_spent_bdt = (total_spent * bdt_rate).quantize(Decimal("0.01"))
    total_remaining_bdt = total_budget_bdt - total_spent_bdt

    has_non_usd = any(c != "USD" for c in currencies_seen)
    recent_qs = Expense.objects.filter(trip__owner=user, trip__is_archived=False)
    if trip_id is not None:
        recent_qs = recent_qs.filter(trip_id=trip_id)
    recent_expenses = recent_qs.select_related("trip").order_by("-date", "-created_at")[:8]
    saved_destinations = get_dashboard_destinations(user)

    scoped_trips = (
        [t for t in all_enriched if t["id"] == trip_id]
        if trip_id is not None
        else all_enriched
    )
    scoped_ongoing = sum(1 for t in scoped_trips if t["status"] == "ongoing")
    scoped_upcoming = sum(1 for t in scoped_trips if t["status"] == "upcoming")
    scoped_completed = sum(1 for t in scoped_trips if t["status"] == "completed")

    return {
        "all_trips": all_enriched,
        "ongoing_trips": ongoing_trips,
        "upcoming_trips": upcoming_trips,
        "completed_trips": completed_trips,
        "recent_expenses": recent_expenses,
        "saved_destinations": saved_destinations,
        "currencies": currencies_seen,
        "has_non_usd": has_non_usd,
        "usd_to_bdt_rate": float(bdt_rate),
        "stats": {
            "base_currency": "USD",
            "has_non_usd": has_non_usd,
            "currencies": currencies_seen,
            "usd_to_bdt_rate": float(bdt_rate),
            "total_trips": len(scoped_trips),
            "ongoing_count": scoped_ongoing,
            "upcoming_count": scoped_upcoming,
            "completed_count": scoped_completed,
            "total_budget": total_budget,
            "total_spent": total_spent,
            "total_remaining": total_remaining,
            "total_remaining_abs": abs(total_remaining),
            "total_budget_bdt": total_budget_bdt,
            "total_spent_bdt": total_spent_bdt,
            "total_remaining_bdt": total_remaining_bdt,
            "total_remaining_bdt_abs": abs(total_remaining_bdt),
            "spent_percent": spent_percent,
            "spent_bar_width": spent_bar_width,
            "is_over_budget": is_over_budget,
        },
    }


def get_dashboard_chart_data(user, trip_id=None):
    """
    Builds JSON-serializable Chart.js datasets for categories and per-trip budgets,
    converting multi-currency amounts to USD so cross-trip comparisons are accurate.
    """
    expenses_qs = Expense.objects.filter(trip__owner=user, trip__is_archived=False)
    trips_qs = Trip.objects.filter(owner=user, is_archived=False).order_by("start_date")

    if trip_id is not None:
        expenses_qs = expenses_qs.filter(trip_id=trip_id)
        trips_qs = trips_qs.filter(pk=trip_id)

    cat_totals_usd = {}
    for row in expenses_qs.values("category", "trip__currency").annotate(
        total=Coalesce(Sum("amount"), Decimal("0.00"))
    ):
        cat_code = row["category"]
        usd_val = convert_to_usd(row["total"], row["trip__currency"])
        cat_totals_usd[cat_code] = (
            cat_totals_usd.get(cat_code, Decimal("0.00")) + usd_val
        )

    cat_labels = []
    cat_values = []
    cat_colors = []
    for code, label in Expense.Category.choices:
        amount = cat_totals_usd.get(code, Decimal("0.00"))
        cat_labels.append(label)
        cat_values.append(float(amount))
        cat_colors.append(CATEGORY_COLORS.get(code, "#6b7280"))

    annotated_trips = trips_qs.annotate(
        spent_total=Coalesce(Sum("expenses__amount"), Decimal("0.00"))
    )[:10]

    trip_labels = []
    trip_budgets = []
    trip_spent = []
    for trip in annotated_trips:
        trip_labels.append(trip.title[:28])
        trip_budgets.append(
            float(convert_to_usd(trip.budget or Decimal("0.00"), trip.currency))
        )
        trip_spent.append(
            float(convert_to_usd(trip.spent_total or Decimal("0.00"), trip.currency))
        )

    return {
        "currency": "USD",
        "category_chart": {
            "labels": cat_labels,
            "values": cat_values,
            "colors": cat_colors,
            "has_data": any(v > 0 for v in cat_values),
        },
        "trip_budget_chart": {
            "labels": trip_labels,
            "budgets": trip_budgets,
            "spent": trip_spent,
            "has_data": len(trip_labels) > 0,
        },
    }


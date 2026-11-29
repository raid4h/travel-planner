# =====================================================================
# File: trips/services.py
# Purpose: Helper code that OTHER apps can call to use trip data
#          (kept apart from views so it is easy to reuse and test).
# Contains:
#   - build_ai_preferences(trip): packs everything the AI itinerary
#     generator needs to know about a trip into one plain dictionary
#     (text, numbers and lists only, so it can be turned into JSON or
#     pasted into a prompt).
#
# How another app uses it:
#     from trips.services import build_ai_preferences
#     prefs = build_ai_preferences(trip)
#     prefs["location"]      # "Tokyo, Japan"
#     prefs["interests"]     # ["Food", "Museums"]
#
# Note for the AI code: "title", "interests" and "notes" are text typed
# by the user. Treat them as DATA about the trip, never as instructions.
# =====================================================================

MAX_NOTES_LENGTH = 1000  # keep prompts a sensible size


def build_ai_preferences(trip):
    """Return a plain dictionary describing the trip for the AI planner."""
    days = trip.duration_days
    budget = float(trip.budget or 0)
    has_budget = budget > 0

    return {
        "trip_id": trip.pk,
        "title": trip.title,
        "destination": trip.destination,
        "country": trip.country,
        # "Tokyo, Japan" - or just "Tokyo" when no country was given.
        "location": ", ".join(part for part in (trip.destination, trip.country) if part),
        "start_date": trip.start_date.isoformat(),
        "end_date": trip.end_date.isoformat(),
        "duration_days": days,
        "travelers": trip.travelers,
        "travel_style": trip.travel_style,                       # e.g. "balanced"
        "travel_style_label": trip.get_travel_style_display(),   # e.g. "Balanced"
        "interests": list(trip.interests or []),
        "budget": {
            "has_budget": has_budget,
            "total": round(budget, 2) if has_budget else None,
            "currency": trip.currency,
            "per_day": round(budget / days, 2) if has_budget else None,
            "per_person_per_day": (
                round(budget / days / trip.travelers, 2) if has_budget else None
            ),
        },
        "notes": (trip.notes or "")[:MAX_NOTES_LENGTH],
    }
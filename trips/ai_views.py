# =====================================================================
# File: trips/ai_views.py
# Purpose: The one address the "Fill with AI" button talks to.
#          URL: /trips/ai-fill/  (name: trips:ai_fill)
# Contains:
#   - ai_fill: receives {"text": "...", "current": {...}} as JSON from the
#     trip form. "current" (optional) holds the values already in the form;
#     with it the sentence is a change to apply ("make it luxury"), without
#     it the sentence creates a trip. Asks trips.ai for form values and
#     answers with JSON:
#         {"ok": true,  "trip": {...form values...}}
#         {"ok": false, "error": "friendly message"}
#     Only logged-in users, only POST, and at most 20 uses per hour per
#     user (so nobody can use up the free Gemini quota by accident).
#     Nothing is saved here: the user reviews the filled form first.
# =====================================================================

import json

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .ai import TripAIError, parse_trip_request

HOURLY_LIMIT = 20


def _fail(message, status):
    return JsonResponse({"ok": False, "error": message}, status=status)


@login_required
@require_POST
def ai_fill(request):
    try:
        body = json.loads(request.body or b"{}")
        text = body.get("text", "") if isinstance(body, dict) else ""
        current = body.get("current") if isinstance(body, dict) else None
    except ValueError:
        return _fail("Could not read your request.", 400)

    # Count only real attempts that reach the AI (not empty/invalid input).
    key = f"trip-ai-fill:{request.user.pk}"
    used = cache.get(key, 0)
    if used >= HOURLY_LIMIT:
        return _fail("You have used the AI a lot this hour. Please fill the form by hand or try later.", 429)

    try:
        trip = parse_trip_request(text, current)
    except TripAIError as error:
        if error.status != 400:
            cache.set(key, used + 1, 3600)
        return _fail(str(error), error.status)

    cache.set(key, used + 1, 3600)
    return JsonResponse({"ok": True, "trip": trip})
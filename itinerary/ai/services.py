from decimal import Decimal

from django.db import transaction

from itinerary.models import AIPlan, ItineraryItem
from itinerary.ai.gemini_client import generate_itinerary
from itinerary.ai.prompts import build_itinerary_prompt
from itinerary.ai.validators import validate_itinerary


def generate_and_save_itinerary(trip):
    # Call the external API before opening a database transaction.
    prompt = build_itinerary_prompt(trip)
    ai_data = generate_itinerary(prompt)
    ai_data = validate_itinerary(ai_data, expected_days=trip.duration_days)

    with transaction.atomic():
        ai_plan = AIPlan.objects.create(
            trip=trip,
            status=AIPlan.Status.GENERATED,
        )

        items = []
        for day in ai_data["days"]:
            for index, activity in enumerate(day["activities"]):
                items.append(
                    ItineraryItem(
                        ai_plan=ai_plan,
                        day_number=day["day_number"],
                        time_block=activity["time_block"],
                        title=activity["title"].strip()[:200],
                        description=activity["description"].strip(),
                        activity_type=activity["activity_type"],
                        location=activity["location"].strip()[:255],
                        estimated_cost=Decimal(str(activity["estimated_cost"])),
                        order=index,
                    )
                )

        ItineraryItem.objects.bulk_create(items)

    return ai_plan

from decimal import Decimal

from django.db import transaction

from budget.models import AIBudgetProposal

from itinerary.models import AIPlan, ItineraryItem
from itinerary.ai.gemini_client import generate_itinerary
from itinerary.ai.prompts import build_itinerary_prompt
from itinerary.ai.validators import validate_itinerary


def get_recommended_activities_budget(trip):
    """
    Get the Activities category recommendation
    from the latest AI Budget Proposal.
    """

    proposal = (
        AIBudgetProposal.objects
        .filter(trip=trip)
        .first()
    )

    if not proposal:
        raise ValueError(
            "Please generate an AI Budget Proposal first "
            "from the Budget section."
        )

    if (proposal.currency or "").upper() != (trip.currency or "").upper():
        raise ValueError(
            "Budget proposal currency does not match trip currency. "
            "Please generate a new AI Budget Proposal."
        )

    for category in proposal.categories or []:
        if category.get("category") == "activities":
            try:
                amount = Decimal(
                    str(category.get("estimated_amount", "0"))
                )
            except Exception:
                amount = Decimal("0")

            if amount > 0:
                return amount

    raise ValueError(
        "No recommended Activities budget found in the AI Budget Proposal. "
        "Please generate a new Budget Proposal."
    )


def generate_and_save_itinerary(trip):

    activities_budget = get_recommended_activities_budget(trip)

    # Build AI prompt using Member 4's recommended Activities budget.
    prompt = build_itinerary_prompt(
        trip,
        activities_budget,
    )

    # Generate and validate AI response.
    ai_data = generate_itinerary(prompt)

    ai_data = validate_itinerary(
        ai_data,
        expected_days=trip.duration_days,
        activities_budget=activities_budget,
    )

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
                        estimated_cost=Decimal(
                            str(activity["estimated_cost"])
                        ),
                        order=index,
                    )
                )

        ItineraryItem.objects.bulk_create(items)

    return ai_plan
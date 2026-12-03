def validate_itinerary(data, expected_days=None):
    """
    Validate and normalize the JSON response received from Gemini AI.
    """

    if not isinstance(data, dict):
        raise ValueError("AI response must be a JSON object.")

    days = data.get("days")

    if not isinstance(days, list) or not days:
        raise ValueError("Itinerary must contain at least one day.")

    if expected_days is not None and len(days) != expected_days:
        raise ValueError(
            f"Itinerary must contain exactly {expected_days} days."
        )

    valid_activity_types = {
        "food",
        "sightseeing",
        "activity",
        "transport",
        "rest",
        "other",
    }

    activity_type_mapping = {
        "beach": "sightseeing",
        "swimming": "activity",
        "water sports": "activity",
        "watersports": "activity",
        "restaurant": "food",
        "meal": "food",
        "breakfast": "food",
        "lunch": "food",
        "dinner": "food",
        "travel": "transport",
        "relaxation": "rest",
    }

    for day in days:
        if not isinstance(day, dict):
            raise ValueError("Invalid day format.")

        if not isinstance(day.get("day_number"), int):
            raise ValueError("Each day must have a valid day number.")

        activities = day.get("activities")

        if not isinstance(activities, list):
            raise ValueError("Activities must be a list.")

        if len(activities) != 3:
            raise ValueError("Each day must contain exactly 3 activities.")

        for activity in activities:
            if not isinstance(activity, dict):
                raise ValueError("Invalid activity format.")

            required_fields = [
                "time_block",
                "title",
                "description",
                "activity_type",
                "location",
                "estimated_cost",
            ]

            for field in required_fields:
                if field not in activity:
                    raise ValueError(
                        f"Activity is missing required field: {field}"
                    )

            activity_type = str(
                activity["activity_type"]
            ).strip().lower()

            if activity_type in valid_activity_types:
                activity["activity_type"] = activity_type
            else:
                activity["activity_type"] = activity_type_mapping.get(
                    activity_type,
                    "other"
                )

            cost = activity["estimated_cost"]

            if isinstance(cost, bool) or not isinstance(cost, (int, float)):
                raise ValueError("Activity cost must be numeric.")

            if cost < 0:
                raise ValueError("Activity cost cannot be negative.")

    return data

from decimal import Decimal, InvalidOperation


ALLOWED_ACTIVITY_TYPES = {"food", "sightseeing", "activity", "transport", "rest", "other"}
EXPECTED_TIME_BLOCKS = ("Morning", "Afternoon", "Evening")
REQUIRED_ACTIVITY_FIELDS = (
    "time_block",
    "title",
    "description",
    "activity_type",
    "location",
    "estimated_cost",
)


def validate_itinerary(data, expected_days=None):
    """Validate and normalize a Gemini itinerary before saving it."""
    if not isinstance(data, dict):
        raise ValueError("AI response must be a JSON object.")

    days = data.get("days")
    if not isinstance(days, list) or not days:
        raise ValueError("Itinerary must contain a non-empty days list.")

    if expected_days is not None and len(days) != expected_days:
        raise ValueError(f"AI must return exactly {expected_days} travel days.")

    normalized_days = []
    for expected_number, day in enumerate(days, start=1):
        if not isinstance(day, dict):
            raise ValueError(f"Day {expected_number} has an invalid format.")

        day_number = day.get("day_number")
        if isinstance(day_number, bool) or not isinstance(day_number, int) or day_number != expected_number:
            raise ValueError("Days must be numbered consecutively starting from 1.")

        activities = day.get("activities")
        if not isinstance(activities, list) or len(activities) != 3:
            raise ValueError(f"Day {expected_number} must contain exactly 3 activities.")

        normalized_activities = []
        seen_time_blocks = []
        for activity in activities:
            if not isinstance(activity, dict):
                raise ValueError(f"Day {expected_number} contains an invalid activity.")

            missing = [field for field in REQUIRED_ACTIVITY_FIELDS if field not in activity]
            if missing:
                raise ValueError(f"Activity is missing required field: {missing[0]}.")

            time_block = str(activity["time_block"]).strip().lower()
            canonical_time = {value.lower(): value for value in EXPECTED_TIME_BLOCKS}.get(time_block)
            if canonical_time is None:
                raise ValueError("Activity time_block must be Morning, Afternoon, or Evening.")
            if canonical_time in seen_time_blocks:
                raise ValueError(f"Day {expected_number} has a duplicate {canonical_time} activity.")
            seen_time_blocks.append(canonical_time)

            activity_type = str(activity["activity_type"]).strip().lower()
            if activity_type not in ALLOWED_ACTIVITY_TYPES:
                raise ValueError(f"Invalid activity_type: {activity_type}.")

            for field in ("title", "description", "location"):
                if not isinstance(activity[field], str):
                    raise ValueError(f"Activity field '{field}' must be text.")
            if not activity["title"].strip():
                raise ValueError("Activity title cannot be empty.")

            cost_value = activity["estimated_cost"]
            if isinstance(cost_value, bool) or not isinstance(cost_value, (int, float, str)):
                raise ValueError("Activity cost must be a non-negative number.")
            try:
                cost = Decimal(str(cost_value))
            except (InvalidOperation, ValueError):
                raise ValueError("Activity cost must be a valid number.")
            if not cost.is_finite() or cost < 0:
                raise ValueError("Activity cost must be a finite, non-negative number.")

            normalized_activities.append({
                **activity,
                "time_block": canonical_time,
                "activity_type": activity_type,
                "estimated_cost": cost,
            })

        if set(seen_time_blocks) != set(EXPECTED_TIME_BLOCKS):
            raise ValueError(f"Day {expected_number} must have Morning, Afternoon, and Evening activities.")

        normalized_days.append({
            "day_number": expected_number,
            "activities": normalized_activities,
        })

    tips = data.get("travel_tips", [])
    if not isinstance(tips, list) or any(not isinstance(tip, str) for tip in tips):
        raise ValueError("travel_tips must be a list of text values.")

    return {"days": normalized_days, "travel_tips": tips}

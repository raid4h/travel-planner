import json
import os
import re
import threading
from decimal import Decimal, InvalidOperation

import requests
from django.db import transaction
from django.db.models import Count, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import AIBudgetProposal, Expense

DEFAULT_GEMINI_MODEL = "gemini-3-flash-preview"
FALLBACK_GEMINI_MODELS = (
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
)
GEMINI_REQUEST_TIMEOUT = (10, 45)
GEMINI_API_URL_TEMPLATE = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)

CATEGORY_COLORS = {
    Expense.Category.FOOD: "#f59e0b",
    Expense.Category.TRANSPORT: "#3b82f6",
    Expense.Category.ACCOMMODATION: "#8b5cf6",
    Expense.Category.ACTIVITIES: "#10b981",
    Expense.Category.SHOPPING: "#ec4899",
    Expense.Category.OTHER: "#6b7280",
}

# Offline fallback rates (units per 1 USD) used only if the live exchange-rate API is unreachable
FALLBACK_USD_RATES = {
    "USD": Decimal("1.0"),
    "EUR": Decimal("0.92"),
    "GBP": Decimal("0.79"),
    "BDT": Decimal("122.0"),
    "INR": Decimal("84.5"),
    "JPY": Decimal("152.0"),
    "CAD": Decimal("1.39"),
    "AUD": Decimal("1.53"),
    "SGD": Decimal("1.34"),
    "THB": Decimal("34.5"),
    "MYR": Decimal("4.45"),
    "CNY": Decimal("7.24"),
    "KRW": Decimal("1390.0"),
    "CHF": Decimal("0.88"),
    "AED": Decimal("3.67"),
    "SAR": Decimal("3.75"),
    "PKR": Decimal("278.0"),
    "NPR": Decimal("135.0"),
    "LKR": Decimal("295.0"),
}

CURRENCY_ALIASES = {
    "YEN": "JPY",
    "RMB": "CNY",
    "TAKA": "BDT",
    "TK": "BDT",
    "RS": "INR",
}


class AIBudgetError(Exception):
    """Raised when Gemini AI budget/pricing generation fails."""


class GeminiKeyRotator:
    """Thread-safe round-robin API key rotator with failover ordering."""

    def __init__(self):
        self._lock = threading.Lock()
        self._index = 0
        self._cached_raw = None
        self._keys = []

    def _load_keys(self):
        raw_multi = os.getenv("GEMINI_API_KEYS", "")
        raw_single = os.getenv("GEMINI_API_KEY", "")
        combined = f"{raw_multi},{raw_single}"
        if combined != self._cached_raw:
            seen = []
            for part in combined.split(","):
                cleaned = part.strip().strip('"').strip("'").strip()
                if cleaned and cleaned not in seen:
                    seen.append(cleaned)
            self._keys = seen
            self._cached_raw = combined
            if self._keys:
                self._index = self._index % len(self._keys)
            else:
                self._index = 0

    def get_ordered_keys_for_request(self):
        """
        Returns all configured keys rotated so the next round-robin key is first,
        followed by fallback keys if the primary key hits a rate/permission error.
        """
        with self._lock:
            self._load_keys()
            if not self._keys:
                return []
            start = self._index % len(self._keys)
            self._index = (start + 1) % len(self._keys)
            return [
                self._keys[(start + offset) % len(self._keys)]
                for offset in range(len(self._keys))
            ]


key_rotator = GeminiKeyRotator()


def _to_decimal(value, default="0.00"):
    if value is None or isinstance(value, bool):
        return Decimal(default)
    raw = str(value).strip()
    if isinstance(value, str):
        cleaned = re.sub(r"[^\d.\-]", "", raw.replace(",", ""))
        if cleaned:
            raw = cleaned
    try:
        parsed = Decimal(raw)
        if not parsed.is_finite():
            return Decimal(default)
        return parsed.quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(default)


def get_usd_rate(currency_code):
    """
    Returns how many units of `currency_code` equal 1 USD using Raidah's cached
    `destinations.services.currency.usd_to` service, with safe offline fallbacks.
    """
    code = (currency_code or "USD").strip().upper()
    code = CURRENCY_ALIASES.get(code, code)
    if code == "USD":
        return Decimal("1.0")

    rate = None
    try:
        from destinations.services.currency import usd_to

        live_rate = usd_to(code)
        if live_rate and live_rate > 0:
            rate = Decimal(str(live_rate))
    except Exception:
        rate = None

    if rate is None or rate <= Decimal("0.00"):
        rate = FALLBACK_USD_RATES.get(code, Decimal("1.0"))
    return rate


def convert_to_usd(amount, currency_code):
    """
    Converts `amount` from `currency_code` into USD using Raidah's cached
    `destinations.services.currency.usd_to` service, with safe fallback rates
    if the external exchange-rate service is offline.
    """
    dec_amount = _to_decimal(amount, default="0.00")
    if dec_amount == Decimal("0.00"):
        return Decimal("0.00")

    rate = get_usd_rate(currency_code)
    if rate == Decimal("1.0"):
        return dec_amount
    return (dec_amount / rate).quantize(Decimal("0.01"))


def get_all_trips_budget_overview(user, status_filter="all"):
    """
    Builds an overview of budgets, spending, USD-converted totals, and pending
    AI proposals across all of the user's trips for the `/budget/` page.
    """
    from trips.models import Trip

    valid_filters = ("all", "ongoing", "upcoming", "completed", "archived")
    current_filter = status_filter if status_filter in valid_filters else "all"

    all_user_trips = (
        Trip.objects.filter(owner=user)
        .annotate(
            spent_total=Coalesce(Sum("expenses__amount"), Decimal("0.00")),
            expense_count=Count("expenses"),
        )
        .prefetch_related("ai_budget_proposals")
        .order_by("start_date")
    )

    counts = {
        "all": 0,
        "ongoing": 0,
        "upcoming": 0,
        "completed": 0,
        "archived": 0,
    }
    total_budget_usd = Decimal("0.00")
    total_spent_usd = Decimal("0.00")
    currencies_seen = []
    filtered_items = []

    for trip in all_user_trips:
        budget = _to_decimal(trip.budget)
        spent = _to_decimal(trip.spent_total)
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

        proposals = list(trip.ai_budget_proposals.all())
        latest_proposal = proposals[0] if proposals else None
        has_pending_ai = bool(latest_proposal and not latest_proposal.is_applied)

        if trip.is_archived:
            counts["archived"] += 1
            matches = current_filter == "archived"
        else:
            counts["all"] += 1
            trip_status = trip.status
            if trip_status in counts:
                counts[trip_status] += 1
            total_budget_usd += budget_usd
            total_spent_usd += spent_usd
            if currency not in currencies_seen:
                currencies_seen.append(currency)
            matches = current_filter in ("all", trip_status)

        if matches:
            filtered_items.append(
                {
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
                    "status": "archived" if trip.is_archived else trip.status,
                    "is_archived": trip.is_archived,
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
                    "has_pending_ai": has_pending_ai,
                }
            )

    total_remaining_usd = total_budget_usd - total_spent_usd
    has_non_usd = any(c != "USD" for c in currencies_seen)

    filter_tabs = [
        ("all", "All Active", counts["all"]),
        ("ongoing", "Ongoing", counts["ongoing"]),
        ("upcoming", "Upcoming", counts["upcoming"]),
        ("completed", "Completed", counts["completed"]),
        ("archived", "Archived", counts["archived"]),
    ]

    return {
        "trips": filtered_items,
        "filter_tabs": filter_tabs,
        "current_filter": current_filter,
        "counts": counts,
        "total_trips_any": counts["all"] + counts["archived"],
        "currencies": currencies_seen,
        "has_non_usd": has_non_usd,
        "stats": {
            "active_count": counts["all"],
            "archived_count": counts["archived"],
            "total_budget_usd": total_budget_usd,
            "total_spent_usd": total_spent_usd,
            "total_remaining_usd": total_remaining_usd,
            "total_remaining_usd_abs": abs(total_remaining_usd),
            "is_over_budget": total_remaining_usd < Decimal("0.00"),
        },
    }


def get_trip_budget_summary(trip):
    """Calculates total spending, remaining budget, and category breakdown via ORM."""
    totals = trip.expenses.aggregate(
        total_spent=Coalesce(Sum("amount"), Decimal("0.00")),
        expense_count=Count("id"),
    )
    total_budget = _to_decimal(trip.budget)
    total_spent = _to_decimal(totals["total_spent"])
    remaining_budget = total_budget - total_spent
    is_over_budget = remaining_budget < Decimal("0.00")

    if total_budget > Decimal("0.00"):
        raw_pct = float((total_spent / total_budget) * Decimal("100"))
        percent_used = round(raw_pct, 1)
        progress_bar_width = min(max(raw_pct, 0.0), 100.0)
    else:
        percent_used = 100.0 if total_spent > Decimal("0.00") else 0.0
        progress_bar_width = 100.0 if total_spent > Decimal("0.00") else 0.0

    grouped_rows = {
        row["category"]: row
        for row in trip.expenses.values("category").annotate(
            total=Coalesce(Sum("amount"), Decimal("0.00")),
            count=Count("id"),
        )
    }

    category_breakdown = []
    for code, label in Expense.Category.choices:
        row = grouped_rows.get(code)
        cat_amount = _to_decimal(row["total"]) if row else Decimal("0.00")
        cat_count = row["count"] if row else 0
        share_pct = (
            round(float((cat_amount / total_spent) * Decimal("100")), 1)
            if total_spent > Decimal("0.00")
            else 0.0
        )
        category_breakdown.append(
            {
                "category": code,
                "label": label,
                "amount": cat_amount,
                "count": cat_count,
                "percentage": share_pct,
                "color": CATEGORY_COLORS.get(code, "#6b7280"),
            }
        )

    return {
        "trip_id": trip.id,
        "currency": trip.currency,
        "total_budget": total_budget,
        "total_spent": total_spent,
        "remaining_budget": remaining_budget,
        "remaining_abs": abs(remaining_budget),
        "expense_count": totals["expense_count"],
        "is_over_budget": is_over_budget,
        "percent_used": percent_used,
        "progress_bar_width": round(progress_bar_width, 1),
        "category_breakdown": category_breakdown,
    }


def set_trip_budget(trip, amount):
    """Updates overall Trip.budget safely."""
    cleaned = _to_decimal(amount, default="-1")
    if cleaned < Decimal("0.00"):
        raise ValueError("Budget cannot be negative.")
    if cleaned > Decimal("9999999999.99"):
        raise ValueError("Budget exceeds maximum allowed limit.")
    trip.budget = cleaned
    trip.save(update_fields=["budget", "updated_at"])
    return trip


def _build_budget_prompt(trip):
    location_str = ", ".join(
        part.strip()
        for part in (trip.destination, trip.country)
        if part and part.strip()
    )
    interests_str = ", ".join(trip.interests) if trip.interests else "general sightseeing"
    existing_budget_hint = (
        f"The traveler currently has a target budget of {trip.budget} {trip.currency}."
        if trip.budget and trip.budget > 0
        else "The traveler has not set a target budget yet; estimate a realistic budget from the itemized costs."
    )
    notes_hint = f"Additional traveler notes: {trip.notes}" if trip.notes else ""
    category_codes = "|".join(code for code, _ in Expense.Category.choices)
    category_list = ", ".join(code for code, _ in Expense.Category.choices)

    return f"""You are a travel cost estimation specialist. Estimate realistic itemized trip expenses tailored to the trip details below.

Trip details:
- Title: {trip.title}
- Destination: {location_str}
- Dates: {trip.start_date} to {trip.end_date} ({trip.duration_days} days)
- Travelers: {trip.travelers} person(s)
- Travel Style: {trip.get_travel_style_display()} ({trip.travel_style})
- Interests: {interests_str}
- Currency: {trip.currency}
- {existing_budget_hint}
{notes_hint}

Return ONLY valid JSON matching this schema (replace angle-bracket placeholders with realistic values):
{{
  "summary": "<brief overview of the pricing rationale>",
  "categories": [
    {{
      "category": "{category_codes}",
      "rationale": "<short note explaining local pricing for this category>"
    }}
  ],
  "proposed_expenses": [
    {{
      "title": "<specific realistic expense item name>",
      "category": "{category_codes}",
      "amount": <positive_number>,
      "notes": "<unit cost breakdown by nights, days, or travelers>"
    }}
  ]
}}

Rules:
1. Estimate every expense amount dynamically in {trip.currency} based on destination cost of living, trip duration, traveler count, travel style, and interests.
2. Every item in proposed_expenses must have a positive numeric amount.
3. Category values MUST strictly be one of: {category_list}.
4. Include as many realistic proposed_expenses as needed to cover the trip's key costs without using placeholder names.
"""


def _extract_gemini_text(payload):
    candidates = payload.get("candidates") or []
    if not candidates:
        raise AIBudgetError("Gemini returned no candidates.")
    parts = candidates[0].get("content", {}).get("parts") or []
    non_thought_texts = [
        p["text"] for p in parts if "text" in p and not p.get("thought", False)
    ]
    raw_text = "\n".join(non_thought_texts).strip()
    if not raw_text and parts:
        raw_text = "\n".join(p.get("text", "") for p in parts).strip()
    if not raw_text:
        raise AIBudgetError("Gemini returned an empty response.")
    # Strip markdown fences if present
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw_text, flags=re.DOTALL)
    if fenced:
        return fenced.group(1)
    return raw_text


def _normalize_ai_proposal(data, currency):
    if not isinstance(data, dict):
        raise AIBudgetError("AI response was not a JSON object.")

    valid_categories = dict(Expense.Category.choices)
    normalized_expenses = []
    category_totals = {}

    for item in data.get("proposed_expenses") or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()[:150]
        cat = str(item.get("category") or "other").strip().lower()
        if cat not in valid_categories:
            cat = Expense.Category.OTHER
        amount = _to_decimal(item.get("amount"), default="0.00")
        if not title or amount <= Decimal("0.00"):
            continue
        category_totals[cat] = category_totals.get(cat, Decimal("0.00")) + amount
        normalized_expenses.append(
            {
                "title": title,
                "category": cat,
                "category_label": valid_categories[cat],
                "amount": str(amount),
                "notes": str(item.get("notes") or "").strip()[:500],
            }
        )

    if not normalized_expenses:
        raise AIBudgetError("AI did not return valid proposed expense items.")

    category_rationales = {}
    for cat_item in data.get("categories") or []:
        if not isinstance(cat_item, dict):
            continue
        cat = str(cat_item.get("category") or "").strip().lower()
        if cat in valid_categories and cat not in category_rationales:
            category_rationales[cat] = str(cat_item.get("rationale") or "").strip()[:300]

    normalized_categories = []
    for cat_code, cat_label in Expense.Category.choices:
        cat_sum = category_totals.get(cat_code, Decimal("0.00"))
        if cat_sum <= Decimal("0.00"):
            continue
        normalized_categories.append(
            {
                "category": cat_code,
                "label": cat_label,
                "estimated_amount": str(cat_sum),
                "rationale": category_rationales.get(cat_code, ""),
            }
        )

    expenses_sum = sum(category_totals.values(), Decimal("0.00"))

    return {
        "currency": currency,
        "recommended_total_budget": str(expenses_sum),
        "proposed_items_total": str(expenses_sum),
        "summary": str(
            data.get("summary") or "AI-estimated budget based on your trip details."
        ).strip(),
        "categories": normalized_categories,
        "proposed_expenses": normalized_expenses,
    }


def serialize_ai_proposal(proposal_obj):
    """Serializes an AIBudgetProposal model instance into a JSON-ready dict."""
    return {
        "id": proposal_obj.id,
        "currency": proposal_obj.currency,
        "recommended_total_budget": str(proposal_obj.recommended_total_budget),
        "proposed_items_total": str(proposal_obj.proposed_items_total),
        "summary": proposal_obj.summary,
        "categories": proposal_obj.categories,
        "proposed_expenses": proposal_obj.proposed_expenses,
        "is_applied": proposal_obj.is_applied,
        "created_at": proposal_obj.created_at.isoformat(),
    }


def get_unapplied_ai_proposal(trip):
    """Returns the latest AI proposal for the trip if it has not yet been applied."""
    latest = trip.ai_budget_proposals.first()
    if latest and not latest.is_applied:
        return serialize_ai_proposal(latest)
    return None


def _get_candidate_gemini_models():
    primary = (
        os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
        .strip()
        .strip('"')
        .strip("'")
        or DEFAULT_GEMINI_MODEL
    )
    models = [primary]
    raw_fallbacks = os.getenv("GEMINI_FALLBACK_MODEL", "").strip()
    extra = (
        [m.strip() for m in raw_fallbacks.split(",") if m.strip()]
        if raw_fallbacks
        else list(FALLBACK_GEMINI_MODELS)
    )
    for m in extra:
        if m and m not in models:
            models.append(m)
    return models


def _build_generation_config(model_name):
    cfg = {
        "responseMimeType": "application/json",
        "temperature": 0.4,
    }
    # Thinking-capable Gemini 3.x non-lite Flash models spend 10-30s on hidden
    # reasoning tokens unless thinkingBudget=0 is set for structured JSON output.
    lower = (model_name or "").lower()
    if "gemini-3" in lower and "lite" not in lower:
        cfg["thinkingConfig"] = {"thinkingBudget": 0}
    return cfg


def _extract_error_detail(resp):
    try:
        msg = resp.json().get("error", {}).get("message")
        if msg:
            return str(msg)[:300]
    except (ValueError, AttributeError):
        pass
    return (resp.text or "")[:300]


def propose_trip_budget_with_ai(trip):
    """
    Calls Google Gemini API using round-robin key rotation + automatic model
    and key failover to propose itemized pricing, computes exact totals, and
    stores the proposal in PostgreSQL.
    """
    ordered_keys = key_rotator.get_ordered_keys_for_request()
    if not ordered_keys:
        raise AIBudgetError(
            "No Gemini API key configured. Add GEMINI_API_KEY or GEMINI_API_KEYS to your .env file."
        )

    models = _get_candidate_gemini_models()
    prompt = _build_budget_prompt(trip)

    last_error = None
    saw_free_tier_403 = False

    for model in models:
        url = GEMINI_API_URL_TEMPLATE.format(model=model)
        request_body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": _build_generation_config(model),
        }

        all_keys_rejected_for_project = True
        for api_key in ordered_keys:
            try:
                resp = requests.post(
                    url,
                    headers={
                        "x-goog-api-key": api_key,
                        "Content-Type": "application/json",
                    },
                    json=request_body,
                    timeout=GEMINI_REQUEST_TIMEOUT,
                )
            except requests.RequestException as exc:
                all_keys_rejected_for_project = False
                last_error = f"Network error contacting Gemini API ({model}): {exc}"
                continue

            if resp.status_code == 200:
                try:
                    raw_json_text = _extract_gemini_text(resp.json())
                    parsed = json.loads(raw_json_text)
                    normalized = _normalize_ai_proposal(parsed, trip.currency)
                    if trip.pk:
                        proposal_obj = AIBudgetProposal.objects.create(
                            trip=trip,
                            currency=normalized["currency"],
                            recommended_total_budget=_to_decimal(
                                normalized["recommended_total_budget"]
                            ),
                            proposed_items_total=_to_decimal(
                                normalized["proposed_items_total"]
                            ),
                            summary=normalized["summary"],
                            categories=normalized["categories"],
                            proposed_expenses=normalized["proposed_expenses"],
                        )
                        return serialize_ai_proposal(proposal_obj)
                    return {**normalized, "id": None, "is_applied": False}
                except (ValueError, KeyError, AIBudgetError) as exc:
                    all_keys_rejected_for_project = False
                    last_error = f"Failed to parse AI pricing response ({model}): {exc}"
                    continue

            detail = _extract_error_detail(resp)

            # Check if this Google Cloud project has Gemini Free Tier disabled
            if resp.status_code == 403 and "free tier is not available" in detail.lower():
                saw_free_tier_403 = True
                last_error = (
                    "Gemini HTTP 403: Your API key belongs to a Google Cloud project where "
                    "the Gemini Free Tier is disabled. Go to https://aistudio.google.com/apikey "
                    "and click 'Create API key in new project' (free, no billing needed), then "
                    "put that new key in your .env file."
                )
                continue

            all_keys_rejected_for_project = False

            # Model deprecated/not found (404) or thinkingConfig rejected (400): switch immediately to next fallback model
            if resp.status_code in (400, 404):
                last_error = f"Gemini API error ({resp.status_code} on {model}): {detail}"
                break

            # Retryable across key pool & fallback models: rate limit (429), quota/auth (401/403), busy server (408/500/502/503/504)
            if resp.status_code in (401, 403, 408, 429, 500, 502, 503, 504):
                last_error = f"Gemini HTTP {resp.status_code} ({model}): {detail}"
                continue

            raise AIBudgetError(f"Gemini API error ({resp.status_code}): {detail}")

        # If every configured key failed with project-level 403 "free tier not available",
        # retrying 3 other models with the exact same disabled project keys wastes time.
        if saw_free_tier_403 and all_keys_rejected_for_project:
            break

    raise AIBudgetError(
        last_error or "All configured Gemini API keys failed or hit rate limits."
    )


@transaction.atomic
def apply_ai_proposal(
    trip,
    proposal=None,
    apply_budget=True,
    apply_expenses=False,
    recommended_budget=None,
    proposed_expenses=None,
    replace_existing_ai=True,
):
    """Saves AI-proposed overall budget and/or itemized expenses to PostgreSQL."""
    if proposal is not None:
        if apply_budget:
            recommended_budget = proposal.recommended_total_budget
        if apply_expenses:
            proposed_expenses = proposal.proposed_expenses

    if recommended_budget is not None:
        budget_dec = _to_decimal(recommended_budget, default="-1")
        if budget_dec >= Decimal("0.00"):
            trip.budget = budget_dec
            trip.save(update_fields=["budget", "updated_at"])

    created_expenses = []
    if proposed_expenses:
        if replace_existing_ai:
            trip.expenses.filter(is_ai_generated=True).delete()

        valid_categories = {code for code, _ in Expense.Category.choices}
        expenses_to_insert = []
        for item in proposed_expenses:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()[:150]
            cat = str(item.get("category") or "other").strip().lower()
            if cat not in valid_categories:
                cat = Expense.Category.OTHER
            amount = _to_decimal(item.get("amount"), default="0.00")
            if not title or amount <= Decimal("0.00"):
                continue
            expenses_to_insert.append(
                Expense(
                    trip=trip,
                    title=title,
                    category=cat,
                    amount=amount,
                    date=trip.start_date,
                    notes=str(item.get("notes") or "").strip()[:500],
                    is_ai_generated=True,
                )
            )
        if expenses_to_insert:
            created_expenses = Expense.objects.bulk_create(expenses_to_insert)

    if proposal is not None:
        proposal.is_applied = True
        proposal.applied_at = timezone.now()
        proposal.save(update_fields=["is_applied", "applied_at"])

    return created_expenses


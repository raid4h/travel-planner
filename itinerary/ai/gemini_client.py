import json
import os
import random
import re
import time
from pathlib import Path

import requests
from dotenv import load_dotenv


# Project root: travel-planner/
BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-3.8-flash"
DEFAULT_FALLBACK_MODEL = "gemini-3.5-flash-lite"
RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}
MAX_ATTEMPTS_PER_MODEL = 2
REQUEST_TIMEOUT = (15, 45)  # connect timeout, response timeout


class GeminiAPIError(ValueError):
    """A safe, user-displayable Gemini API or response error."""


def _extract_response_text(payload):
    candidates = payload.get("candidates") or []
    if not candidates:
        feedback = payload.get("promptFeedback") or {}
        reason = feedback.get("blockReason")
        if reason:
            raise GeminiAPIError(f"Gemini could not process this prompt ({reason}).")
        raise GeminiAPIError("Gemini returned no response candidates.")

    parts = candidates[0].get("content", {}).get("parts") or []
    text_parts = [
        part.get("text", "")
        for part in parts
        if isinstance(part, dict)
        and part.get("text")
        and not part.get("thought", False)
    ]
    response_text = "\n".join(text_parts).strip()
    if not response_text:
        raise GeminiAPIError("Gemini returned an empty response.")
    return response_text


def _parse_json_response(response_text):
    cleaned = response_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise GeminiAPIError("Gemini returned invalid JSON. Please try generating again.") from exc

    if not isinstance(parsed, dict):
        raise GeminiAPIError("Gemini response must be a JSON object.")
    return parsed


def _error_detail(response):
    try:
        error_data = response.json().get("error", {})
        message = error_data.get("message")
        if message:
            return str(message)[:400]
    except (ValueError, AttributeError):
        pass
    return response.text[:400] or "No error details were provided."


def generate_itinerary(prompt):
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise GeminiAPIError("Gemini API key is not configured. Check GEMINI_API_KEY in your .env file.")

    primary_model = os.getenv("GEMINI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    fallback_model = os.getenv("GEMINI_FALLBACK_MODEL", DEFAULT_FALLBACK_MODEL).strip() or DEFAULT_FALLBACK_MODEL
    models = [primary_model]
    if fallback_model and fallback_model != primary_model:
        models.append(fallback_model)

    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "maxOutputTokens": 4096,
        },
    }

    last_error = None
    for model in models:
        url = API_URL.format(model=model)
        for attempt in range(MAX_ATTEMPTS_PER_MODEL):
            try:
                response = requests.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=REQUEST_TIMEOUT,
                )

                if response.status_code in RETRYABLE_STATUS_CODES:
                    last_error = f"{model} returned HTTP {response.status_code}: {_error_detail(response)}"
                    if attempt + 1 < MAX_ATTEMPTS_PER_MODEL:
                        time.sleep(min((2 ** attempt) + random.uniform(0, 0.5), 5))
                        continue
                    break  # Try the fallback model.

                if not response.ok:
                    raise GeminiAPIError(
                        f"Gemini API returned HTTP {response.status_code}: {_error_detail(response)}"
                    )

                return _parse_json_response(_extract_response_text(response.json()))

            except requests.Timeout:
                last_error = f"{model} timed out while generating the itinerary."
                if attempt + 1 < MAX_ATTEMPTS_PER_MODEL:
                    time.sleep(min((2 ** attempt) + random.uniform(0, 0.5), 5))
                    continue
                break  # Try the fallback model.
            except requests.RequestException as exc:
                last_error = f"Could not connect to Gemini ({type(exc).__name__})."
                if attempt + 1 < MAX_ATTEMPTS_PER_MODEL:
                    time.sleep(min((2 ** attempt) + random.uniform(0, 0.5), 5))
                    continue
                break  # Try the fallback model.
            except (ValueError, KeyError, TypeError) as exc:
                if isinstance(exc, GeminiAPIError):
                    raise
                raise GeminiAPIError("Gemini returned an unexpected response format.") from exc

    model_names = " and ".join(models)
    raise GeminiAPIError(
        f"Gemini is temporarily unavailable. Tried {model_names}. "
        f"Last issue: {last_error or 'No response received.'} Please try again later."
    )

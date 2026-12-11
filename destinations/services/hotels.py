"""
destinations/services/hotels.py            (Raidah: Destinations / Map / Weather)

WHAT THIS FILE DOES
Finds hotels near a place and decides which ones fit a trip's budget.

WHERE THE DATA COMES FROM
Hotel names, positions, star ratings and websites come from OpenStreetMap,
through the free "Overpass API" (no API key needed). OpenStreetMap has NO price
data, so the nightly price we show is an ESTIMATE based on the star rating
(see STAR_PRICES_USD below). The website labels the price "est." so nobody
mistakes it for a real quote. A real booking API could replace estimate_price_usd()
later without changing anything else.

HOW "WITHIN BUDGET" IS DECIDED  (see budget_allowance)
  money for hotels  = trip budget x 40%          (the rest is food, travel, fun)
  per night         = money for hotels / number of nights
  per room          = per night / rooms needed   (2 travelers share a room)
A hotel is shown only if its estimated price per night is <= that amount.
"""
import json
import math
import time
from pathlib import Path
from urllib.parse import quote_plus, urlparse

import requests

from .currency import CurrencyError, usd_to

# The public Overpass servers (free, run by volunteers). If one is slow or down
# we try the next one.
OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://maps.vk.com/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
# Overpass asks apps to identify themselves with a User-Agent header.
USER_AGENT = "TravelPlannerCSE327/1.0 (university project)"

SEARCH_RADIUS_KM = 3     # look for hotels within 3 km of the place
MAX_ELEMENTS = 120       # ask Overpass for at most this many places
MAX_RESULTS = 25         # show at most this many hotels
SERVER_TIMEOUT = 12      # seconds Overpass may spend on our query
REQUEST_TIMEOUT = (5, 15)  # (connect, read) seconds we wait for each server

# Search answers are saved as small files so they survive restarting the server.
# A saved answer younger than FRESH_SECONDS is used without asking Overpass again.
# If Overpass is down, an OLDER saved answer is still used (better than nothing).
CACHE_DIR = Path(__file__).resolve().parent.parent / "hotel_cache"
FRESH_SECONDS = 24 * 60 * 60

# DEMO SAFETY NET: real search answers (copied from hotel_cache) that are committed to Git
# in destinations/hotel_seed/, so EVERY teammate's laptop has them without calling Overpass.
# They use exactly the same file format as hotel_cache.
SEED_DIR = Path(__file__).resolve().parent.parent / "hotel_seed"

LODGING_SHARE = 0.40      # part of the trip budget we assume goes to the hotel

# Estimated price of ONE room for ONE night, in US dollars.
STAR_PRICES_USD = {1: 40, 2: 60, 3: 90, 4: 160, 5: 300}
# Used when OpenStreetMap has no star rating for the place.
KIND_PRICES_USD = {"hostel": 25, "guest_house": 55, "motel": 50, "hotel": 80}


class HotelError(Exception):
    """Raised when Overpass cannot be reached. The view turns it into a friendly message."""


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def distance_km(lat1, lon1, lat2, lon2):
    """Straight-line distance between two coordinates (haversine formula)."""
    radius = 6371.0  # Earth's radius in km
    p1, p2 = math.radians(lat1), math.radians(lat2)
    d_lat = p2 - p1
    d_lon = math.radians(lon2 - lon1)
    a = math.sin(d_lat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(d_lon / 2) ** 2
    return radius * 2 * math.asin(math.sqrt(a))


def parse_stars(value):
    """OpenStreetMap writes stars as '4', '4S', '3.5' ... Return a whole number 1-5, or None."""
    if not value:
        return None
    digits = ""
    for char in str(value).strip():
        if char.isdigit() or char == ".":
            digits += char
        else:
            break
    try:
        stars = round(float(digits))
    except ValueError:
        return None
    return stars if 1 <= stars <= 5 else None


def clean_website(tags):
    """
    Return a safe http(s) website address, or '' if there is none.
    OpenStreetMap is edited by the public, so we must never trust the text: a
    value like 'javascript:...' would be dangerous in a link. We accept only
    http and https.
    """
    raw = (tags.get("website") or tags.get("contact:website") or tags.get("url") or "").strip()
    if not raw or " " in raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw  # 'hotel-example.com' -> 'https://hotel-example.com'
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or "." not in parsed.netloc:
        return ""
    return raw


def estimate_price_usd(stars, kind):
    """Our ESTIMATE of one room for one night, in US dollars (not a real quote)."""
    if stars:
        return STAR_PRICES_USD[stars]
    return KIND_PRICES_USD.get(kind, 80)


def build_address(tags):
    """Join the address parts OpenStreetMap has, e.g. '1 Main St, Tokyo'."""
    street = " ".join(p for p in (tags.get("addr:housenumber"), tags.get("addr:street")) if p)
    return ", ".join(p for p in (street, tags.get("addr:city")) if p)


# ---------------------------------------------------------------------------
# Step 1: ask OpenStreetMap (Overpass) for the hotels around a point
# ---------------------------------------------------------------------------

def read_saved(lat, lon):
    """Return (elements, age_in_seconds) from the saved file, or (None, None)."""
    try:
        data = json.loads((CACHE_DIR / ("%s_%s.json" % (lat, lon))).read_text(encoding="utf-8"))
        return data["elements"], time.time() - data["saved_at"]
    except (OSError, ValueError, KeyError):
        return None, None


def read_seed(lat, lon):
    """Return the elements from a committed demo file (hotel_seed/), or None if there is none."""
    try:
        data = json.loads((SEED_DIR / ("%s_%s.json" % (lat, lon))).read_text(encoding="utf-8"))
        return data["elements"]
    except (OSError, ValueError, KeyError):
        return None


def write_saved(lat, lon, elements):
    """Save an Overpass answer to disk. Failing to save must never break the search."""
    try:
        CACHE_DIR.mkdir(exist_ok=True)
        # A .gitignore containing "*" makes Git ignore this whole folder, so saved
        # search files never end up in a commit.
        (CACHE_DIR / ".gitignore").write_text("*\n", encoding="utf-8")
        (CACHE_DIR / ("%s_%s.json" % (lat, lon))).write_text(
            json.dumps({"saved_at": time.time(), "elements": elements}), encoding="utf-8")
    except OSError as error:
        print("[hotels] could not save cache file:", error)


def build_query(lat, lon):
    """
    Overpass QL: every hotel / hostel / guest house / motel that has a name,
    inside a square around the point. A square ("bbox") is MUCH faster for
    Overpass than a circle, and exact tag matches are faster than patterns.
    """
    d_lat = SEARCH_RADIUS_KM / 111.0                                    # 1 degree of latitude ~ 111 km
    d_lon = SEARCH_RADIUS_KM / (111.0 * max(math.cos(math.radians(lat)), 0.01))
    box = "%.5f,%.5f,%.5f,%.5f" % (lat - d_lat, lon - d_lon, lat + d_lat, lon + d_lon)
    kinds = "".join('nwr["tourism"="%s"]["name"];' % kind for kind in KIND_PRICES_USD)
    return "[out:json][timeout:%d][bbox:%s];(%s);out center tags %d;" % (
        SERVER_TIMEOUT, box, kinds, MAX_ELEMENTS)


def fetch_elements(lat, lon):
    """
    Return (elements, is_old). `elements` is the raw hotel list; `is_old` is True when
    Overpass could not be reached and we are showing an older saved answer.
    """
    saved, age = read_saved(lat, lon)
    if saved is not None and age < FRESH_SECONDS:
        return saved, False  # recent enough: no need to ask Overpass at all

    seed = read_seed(lat, lon)
    if seed is not None:
        return seed, False   # a committed demo file exists for this place: use it, no waiting

    query = build_query(lat, lon)
    last_error = None
    for url in OVERPASS_URLS:  # try each server until one answers
        try:
            response = requests.post(
                url, data={"data": query}, headers={"User-Agent": USER_AGENT},
                timeout=REQUEST_TIMEOUT)
            response.raise_for_status()
            elements = response.json()["elements"]
            write_saved(lat, lon, elements)
            return elements, False
        except (requests.RequestException, ValueError, KeyError) as error:
            last_error = error
            print("[hotels] Overpass server failed:", url, error)  # visible in the runserver terminal

    if saved is not None:
        return saved, True  # Overpass is down: fall back to the older saved answer
    raise HotelError("The hotel service is busy. Try again in a minute.") from last_error


def parse_elements(elements, lat, lon):
    """Turn Overpass's raw data into clean dictionaries, nearest first."""
    hotels = []
    for item in elements:
        tags = item.get("tags", {})
        # Nodes have lat/lon directly; ways and relations give a 'center' point.
        point = item if "lat" in item else item.get("center")
        if not point or not tags.get("name"):
            continue
        kind = tags.get("tourism", "hotel")
        stars = parse_stars(tags.get("stars"))
        name = tags["name"].strip()
        hotels.append({
            "id": "%s/%s" % (item.get("type", "node"), item.get("id")),
            "name": name,
            "kind": kind,
            "stars": stars,
            "latitude": point["lat"],
            "longitude": point["lon"],
            "address": build_address(tags),
            "website": clean_website(tags),
            # When a hotel has no website we still give a link: a Google Maps search for it.
            "maps_url": "https://www.google.com/maps/search/?api=1&query=" + quote_plus(
                "%s %s,%s" % (name, point["lat"], point["lon"])),
            "price_usd": estimate_price_usd(stars, kind),
            "distance_km": round(distance_km(lat, lon, point["lat"], point["lon"]), 1),
        })
    hotels = [h for h in hotels if h["distance_km"] <= SEARCH_RADIUS_KM * 1.5]  # drop far square corners
    hotels.sort(key=lambda h: h["distance_km"])
    return hotels


# ---------------------------------------------------------------------------
# Step 2: work out the trip's hotel budget
# ---------------------------------------------------------------------------

def budget_allowance(trip):
    """
    How much the trip can spend on ONE room for ONE night, in the trip's currency.
    Returns None when there is no budget to compare with (no trip, or budget 0).
    """
    if trip is None or not trip.budget or trip.budget <= 0:
        return None
    nights = max(trip.duration_days - 1, 1)        # 3-day trip = 2 nights (at least 1)
    rooms = max(math.ceil(trip.travelers / 2), 1)  # 2 people per room
    per_night = float(trip.budget) * LODGING_SHARE / nights / rooms
    return {
        "per_night": round(per_night, 2),
        "currency": trip.currency,
        "nights": nights,
        "rooms": rooms,
        "share_percent": int(LODGING_SHARE * 100),
    }


# ---------------------------------------------------------------------------
# The one function the API view calls
# ---------------------------------------------------------------------------

def search_hotels(lat, lon, trip=None):
    """
    Find hotels near (lat, lon), show their prices in the TRIP'S currency, and, when
    the trip has a budget, keep only the hotels whose estimated nightly price fits it.

    Returns a dictionary the frontend can show directly:
      hotels       the hotels to display (already filtered and limited)
      total_found  how many hotels exist nearby before the budget filter
      currency     the currency of every price (the trip's currency, or USD without a trip)
      budget       the allowance used (or None if hotels were not filtered)
      estimates    our price table in that currency (for the "How are prices estimated?" box)
      notice       an optional sentence explaining why hotels were not filtered
    """
    # Round to ~1 km so nearby searches share one cached Overpass answer.
    lat, lon = round(lat, 2), round(lon, 2)
    elements, is_old = fetch_elements(lat, lon)
    hotels = parse_elements(elements, lat, lon)

    result = {"total_found": len(hotels), "currency": "USD", "budget": None, "notice": ""}
    allowance = None
    rate = 1.0  # how many units of the result currency equal 1 USD (1.0 = stay in dollars)

    if trip is None:
        result["notice"] = "Open this page from one of your trips to see prices in its currency and filter by its budget."
    else:
        # Step A: prices are ALWAYS shown in the trip's currency, whether or not the trip has a budget.
        code = (trip.currency or "USD").upper()
        try:
            rate = usd_to(code)  # how many trip-currency units equal 1 USD
            result["currency"] = code
            allowance = budget_allowance(trip)
            # Step B: only a trip WITH a budget filters the hotels.
            if allowance is None:
                result["notice"] = "This trip has no budget yet, so hotels are not filtered."
            else:
                result["budget"] = allowance
        except CurrencyError:
            rate = 1.0
            result["notice"] = ("Could not convert prices to %s, so they are shown "
                                "in US dollars without a budget filter." % code)

    if is_old:
        result["notice"] = (result["notice"] + " " if result["notice"] else "") + \
            "The live hotel service is busy, so these results were saved earlier."

    for hotel in hotels:
        hotel["price_per_night"] = round(hotel.pop("price_usd") * rate, 2)

    if result["budget"] is not None:
        hotels = [h for h in hotels if h["price_per_night"] <= allowance["per_night"]]

    # Our estimate table, converted to the same currency, so the page can explain the prices.
    result["estimates"] = {
        "stars": {str(stars): round(price * rate, 2) for stars, price in STAR_PRICES_USD.items()},
        "kinds": {kind: round(price * rate, 2) for kind, price in KIND_PRICES_USD.items()},
    }
    result["hotels"] = hotels[:MAX_RESULTS]
    return result
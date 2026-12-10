"""
destinations/services/itinerary_stops.py        (Raidah: Destinations / Map / Weather)

WHAT THIS FILE DOES
Turns Mariam's saved itinerary (ItineraryItem rows) into the "stops" our map draws.

  ItineraryItem (Mariam's table)          stop (what map.js expects)
  ----------------------------------      ------------------------------------
  day_number                          ->  day
  order                               ->  order
  title                               ->  title
  time_block  e.g. "9:00 AM - 11 AM"  ->  start_time
  activity_type  e.g. "food"          ->  category  ("Food")
  location, description               ->  location, description (shown in the popup)
  latitude, longitude                 ->  latitude, longitude

We only READ Mariam's data. We never change her tables.

ABOUT MISSING COORDINATES
An AI can forget or get a place's coordinates wrong, so for any item with NO usable
latitude/longitude we ask OpenStreetMap's search (Nominatim) for the place name,
adding the trip's destination to the search ("Senso-ji Temple, Tokyo"). Answers are
remembered in Django's cache so each place is looked up only once. Nominatim allows
about 1 request per second, so a few missing places make the first load a bit slower.
Items we still cannot place are skipped (activities like "Rest at hotel" have no spot).
"""
import time

import requests
from django.core.cache import cache

try:
    from .geocoding import USER_AGENT  # reuse the identification our search already sends
except ImportError:  # pragma: no cover - only if geocoding.py names it differently
    USER_AGENT = "TravelPlannerCSE327/1.0 (university project)"

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
MAX_LOOKUPS = 12                 # look up at most this many missing places per page load
PAUSE_SECONDS = 1.1              # Nominatim's rule: at most one request per second
CACHE_SECONDS = 30 * 24 * 3600   # remember a found place for 30 days
MISS_SECONDS = 24 * 3600         # remember "not found" for a day (so we do not keep retrying)


def valid_point(latitude, longitude):
    """True when the two numbers are real map coordinates (not empty, not 0/0, not out of range)."""
    try:
        lat, lon = float(latitude), float(longitude)
    except (TypeError, ValueError):
        return False
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return False
    return not (lat == 0 and lon == 0)  # 0,0 is the classic "AI had no idea" answer


def lookup_place(query):
    """
    Ask Nominatim for one place. Returns (latitude, longitude, from_network) or
    (None, None, from_network). `from_network` tells the caller whether we really
    made a request (so it knows whether to pause before the next one).
    """
    key = "stopgeo:" + query.lower().strip()
    cached = cache.get(key)
    if cached is not None:
        return (cached[0], cached[1], False) if cached else (None, None, False)

    try:
        response = requests.get(
            NOMINATIM_URL,
            params={"q": query, "format": "json", "limit": 1, "accept-language": "en"},
            headers={"User-Agent": USER_AGENT},
            timeout=10,
        )
        response.raise_for_status()
        results = response.json()
    except (requests.RequestException, ValueError) as error:
        print("[itinerary] could not look up", query, error)  # visible in the runserver terminal
        return None, None, True  # do not cache a failure caused by the network

    if results:
        lat, lon = float(results[0]["lat"]), float(results[0]["lon"])
        cache.set(key, [lat, lon], CACHE_SECONDS)
        return lat, lon, True
    cache.set(key, [], MISS_SECONDS)  # an empty list = "searched, nothing found"
    return None, None, True


def build_stops(items, trip):
    """
    `items` = the plan's ItineraryItem rows (already sorted by day and order).
    Returns a list of stop dictionaries for map.js, skipping items with no position.
    """
    stops = []
    lookups = 0
    for item in items:
        latitude, longitude = item.latitude, item.longitude

        if not valid_point(latitude, longitude):
            latitude = longitude = None
            name = (item.location or "").strip()
            if name and lookups < MAX_LOOKUPS:
                # Add the trip's destination so "Central Park" is found in the right city.
                query = "%s, %s" % (name, trip.destination) if trip.destination else name
                lat, lon, used_network = lookup_place(query)
                if used_network:
                    lookups += 1
                    time.sleep(PAUSE_SECONDS)  # be polite to the free service
                if lat is not None:
                    latitude, longitude = lat, lon

        if latitude is None:
            continue  # nothing to draw for this item

        stops.append({
            "id": item.pk,
            "title": item.title,
            "day": item.day_number,
            "order": item.order,
            "latitude": float(latitude),
            "longitude": float(longitude),
            "start_time": item.time_block,
            "category": item.get_activity_type_display(),
            "location": item.location,
            "description": (item.description or "")[:200],  # keep the popup short
        })
    return stops
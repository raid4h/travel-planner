"""
destinations/services/currency.py          (Raidah: Destinations / Map / Weather)

WHY THIS FILE EXISTS
A trip's budget is stored in the trip's own currency (Trip.currency, e.g. "BDT"),
but our hotel price ESTIMATES are in US dollars. To compare the two we need an
exchange rate. This file asks a free service (open.er-api.com, no API key)
for "how many <currency> is 1 USD?".

The rate is kept in Django's cache for 12 hours, because the service only
updates its rates once a day and we do not want to call it on every search.
"""
import requests
from django.core.cache import cache

RATES_URL = "https://open.er-api.com/v6/latest/USD"
CACHE_SECONDS = 12 * 60 * 60  # 12 hours


class CurrencyError(Exception):
    """Raised when we cannot get an exchange rate. The view turns it into a friendly note."""


def usd_to(currency_code):
    """Return how many units of `currency_code` equal 1 US dollar (e.g. 'BDT' -> 122.5)."""
    code = (currency_code or "USD").upper()
    if code == "USD":
        return 1.0  # nothing to convert

    # All rates come in one answer, so we cache the whole table, not one currency.
    rates = cache.get("usd-rates")
    if rates is None:
        try:
            response = requests.get(RATES_URL, timeout=10)
            response.raise_for_status()
            rates = response.json()["rates"]
        except (requests.RequestException, ValueError, KeyError) as error:
            raise CurrencyError("Could not load exchange rates.") from error
        cache.set("usd-rates", rates, CACHE_SECONDS)

    if code not in rates:
        raise CurrencyError("No exchange rate for " + code + ".")
    return float(rates[code])

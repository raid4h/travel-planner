# =====================================================================
# File: trips/test_ai.py
# Purpose: Tests for "Fill with AI" (trips/ai.py and trips/ai_views.py).
#          The real Gemini is never called: a fake answer is used, so
#          these tests are free, fast and work without a key.
#          Run with:  python manage.py test trips.test_ai
# Contains:
#   - AIKeysTests:    reading GEMINI_API_KEYS / GEMINI_API_KEY
#   - AICleaningTests: bad or odd AI answers are made safe
#   - AICallTests:    key rotation, quota/timeouts, friendly errors
#   - AIViewTests:    the /trips/ai-fill/ address (login, POST only,
#                     JSON in/out, hourly limit, nothing saved)
# =====================================================================

import json
import os
from datetime import date
from unittest import mock

import requests
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase

from . import ai
from .models import Trip

User = get_user_model()
TODAY = date(2026, 11, 29)

GOOD_ANSWER = {
    "title": "Tokyo Food Trip",
    "destination": "Tokyo",
    "country": "Japan",
    "start_date": "2027-03-01",
    "duration_days": 5,
    "travelers": 2,
    "travel_style": "luxury",
    "interests": ["Food", "Nightlife"],
    "budget": 6000,
    "currency": "usd",
    "notes": "Book restaurants early.",
}


def fake_response(status=200, answer=None, raw_text=None):
    """Looks like the object requests.post returns."""
    response = mock.Mock()
    response.status_code = status
    text = raw_text if raw_text is not None else json.dumps(answer if answer is not None else GOOD_ANSWER)
    response.json.return_value = {"candidates": [{"content": {"parts": [{"text": text}]}}]}
    return response


def with_keys(keys):
    return mock.patch.dict(os.environ, {"GEMINI_API_KEYS": keys, "GEMINI_API_KEY": ""})


class AIKeysTests(SimpleTestCase):
    def test_reads_one_key(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEYS": "", "GEMINI_API_KEY": "k1"}):
            self.assertEqual(ai.get_api_keys(), ["k1"])

    def test_reads_many_keys_and_removes_duplicates_and_spaces(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEYS": " k1 , k2,k1 ,", "GEMINI_API_KEY": "k2"}):
            self.assertEqual(ai.get_api_keys(), ["k1", "k2"])

    def test_no_keys(self):
        with with_keys(""):
            self.assertEqual(ai.get_api_keys(), [])


class AICleaningTests(TestCase):  # TestCase because one test uses the real TripForm
    def clean(self, **overrides):
        data = dict(GOOD_ANSWER, **overrides)
        return ai.clean_ai_result(data, TODAY)

    def test_good_answer(self):
        result = self.clean()
        self.assertEqual(result["destination"], "Tokyo")
        self.assertEqual(result["start_date"], "2027-03-01")
        self.assertEqual(result["end_date"], "2027-03-05")   # 5 days, both ends count
        self.assertEqual(result["travelers"], 2)
        self.assertEqual(result["travel_style"], "luxury")
        self.assertEqual(result["budget"], "6000")
        self.assertEqual(result["currency"], "USD")
        self.assertEqual(result["interests"], ["Food", "Nightlife"])

    def test_no_destination_is_an_error(self):
        for value in ("", None, "   "):
            with self.subTest(value=value):
                with self.assertRaises(ai.TripAIError):
                    self.clean(destination=value)

    def test_answer_that_is_not_an_object(self):
        for bad in ([], "text", 5, None):
            with self.subTest(bad=bad):
                with self.assertRaises(ai.TripAIError):
                    ai.clean_ai_result(bad, TODAY)

    def test_missing_dates_stay_empty(self):
        result = self.clean(start_date=None, duration_days=None)
        self.assertEqual((result["start_date"], result["end_date"]), ("", ""))
        result = self.clean(start_date="not a date")
        self.assertEqual((result["start_date"], result["end_date"]), ("", ""))

    def test_start_without_duration_gives_a_one_day_trip(self):
        result = self.clean(duration_days=None)
        self.assertEqual(result["end_date"], result["start_date"])

    def test_numbers_are_kept_in_range(self):
        self.assertEqual(self.clean(travelers=0)["travelers"], 1)
        self.assertEqual(self.clean(travelers=9999)["travelers"], ai.MAX_TRAVELERS)
        self.assertEqual(self.clean(travelers="abc")["travelers"], 1)
        self.assertEqual(self.clean(duration_days=100000)["end_date"], "2028-02-28")  # capped at 365 days
        self.assertEqual(self.clean(budget=-50)["budget"], "")
        self.assertEqual(self.clean(budget="lots")["budget"], "")
        self.assertEqual(self.clean(budget=None)["budget"], "")
        self.assertEqual(self.clean(budget=10 ** 15)["budget"], "999999999")

    def test_unknown_style_and_bad_currency_get_defaults(self):
        self.assertEqual(self.clean(travel_style="fancy")["travel_style"], "balanced")
        self.assertEqual(self.clean(travel_style="Budget")["travel_style"], "budget")
        self.assertEqual(self.clean(currency="dollars")["currency"], "USD")
        self.assertEqual(self.clean(currency=None)["currency"], "USD")

    def test_interests_are_tidied(self):
        result = self.clean(interests=[" Food ", "food", "", "x" * 100, "A", "B", "C", "D", "E"])
        self.assertEqual(len(result["interests"]), 6)
        self.assertEqual(result["interests"][0], "Food")
        self.assertEqual(len(result["interests"][1]), Trip.MAX_INTEREST_LENGTH)
        self.assertEqual(self.clean(interests="Food")["interests"], [])  # not a list

    def test_texts_are_cut_to_fit_the_form(self):
        result = self.clean(title="t" * 500, country="c" * 500, notes="n" * 5000)
        self.assertEqual(len(result["title"]), 120)
        self.assertEqual(len(result["country"]), 100)
        self.assertEqual(len(result["notes"]), 500)

    def test_missing_title_is_made_up_from_destination(self):
        self.assertEqual(self.clean(title="")["title"], "Trip to Tokyo")

    def test_result_passes_the_real_trip_form(self):
        from .forms import TripForm
        values = self.clean()
        values["interests"] = ", ".join(values["interests"])
        self.assertTrue(TripForm(values).is_valid(), TripForm(values).errors)


@mock.patch("trips.ai.timezone.localdate", return_value=TODAY)
class AICallTests(SimpleTestCase):
    def test_success(self, _today):
        with with_keys("k1"), mock.patch("trips.ai.requests.post", return_value=fake_response()) as post:
            result = ai.parse_trip_request("5 days in Tokyo in March, 2 people, luxury")
        self.assertEqual(result["destination"], "Tokyo")
        self.assertEqual(post.call_args.kwargs["headers"]["x-goog-api-key"], "k1")
        prompt = post.call_args.kwargs["json"]["contents"][0]["parts"][0]["text"]
        self.assertIn("5 days in Tokyo", prompt)
        self.assertIn("2026-11-29", prompt)  # today's date is given to the AI

    def test_answer_wrapped_in_a_list_is_accepted(self, _today):
        with with_keys("k1"), mock.patch("trips.ai.requests.post",
                                         return_value=fake_response(raw_text=json.dumps([GOOD_ANSWER]))):
            self.assertEqual(ai.parse_trip_request("a trip to Tokyo")["destination"], "Tokyo")

    def test_short_and_long_input_never_reach_the_ai(self, _today):
        with with_keys("k1"), mock.patch("trips.ai.requests.post") as post:
            for text in ("", "  hi ", "x" * 501):
                with self.subTest(length=len(text)):
                    with self.assertRaises(ai.TripAIError) as caught:
                        ai.parse_trip_request(text)
                    self.assertEqual(caught.exception.status, 400)
            post.assert_not_called()

    def test_no_key_gives_a_friendly_error(self, _today):
        with with_keys(""), mock.patch("trips.ai.requests.post") as post:
            with self.assertRaises(ai.TripAIError) as caught:
                ai.parse_trip_request("5 days in Tokyo")
        self.assertIn("not set up", str(caught.exception))
        post.assert_not_called()

    def test_next_key_is_used_when_the_first_is_out_of_quota(self, _today):
        with with_keys("k1,k2"), mock.patch(
            "trips.ai.requests.post", side_effect=[fake_response(429), fake_response()]
        ) as post:
            result = ai.parse_trip_request("5 days in Tokyo")
        self.assertEqual(result["destination"], "Tokyo")
        used = [call.kwargs["headers"]["x-goog-api-key"] for call in post.call_args_list]
        self.assertEqual(used, ["k1", "k2"])

    def test_all_keys_out_of_quota(self, _today):
        with with_keys("k1,k2"), mock.patch("trips.ai.requests.post", return_value=fake_response(429)):
            with self.assertRaises(ai.TripAIError) as caught:
                ai.parse_trip_request("5 days in Tokyo")
        self.assertEqual(caught.exception.status, 429)
        self.assertIn("limit", str(caught.exception))

    def test_refused_key(self, _today):
        with with_keys("bad"), mock.patch("trips.ai.requests.post", return_value=fake_response(400)):
            with self.assertRaises(ai.TripAIError) as caught:
                ai.parse_trip_request("5 days in Tokyo")
        self.assertIn("key", str(caught.exception))
        self.assertNotIn("bad", str(caught.exception))  # a key is never shown

    @mock.patch("trips.ai.time.sleep")
    def test_busy_google_is_retried_once(self, _sleep, _today):
        with with_keys("k1"), mock.patch(
            "trips.ai.requests.post", side_effect=[fake_response(503), fake_response()]
        ) as post:
            result = ai.parse_trip_request("5 days in Tokyo")
        self.assertEqual(result["destination"], "Tokyo")
        self.assertEqual(post.call_count, 2)

    @mock.patch("trips.ai.time.sleep")
    def test_google_busy_every_time_gives_a_busy_message(self, _sleep, _today):
        with with_keys("k1"), mock.patch("trips.ai.requests.post", return_value=fake_response(503)) as post:
            with self.assertRaises(ai.TripAIError) as caught:
                ai.parse_trip_request("5 days in Tokyo")
        self.assertIn("busy", str(caught.exception))
        self.assertEqual(caught.exception.status, 503)
        self.assertEqual(post.call_count, 2)  # one try plus one retry, then it stops

    def test_other_errors_are_not_retried_and_do_not_try_other_keys(self, _today):
        with with_keys("k1,k2"), mock.patch("trips.ai.requests.post", return_value=fake_response(404)) as post:
            with self.assertRaises(ai.TripAIError) as caught:
                ai.parse_trip_request("5 days in Tokyo")
        self.assertIn("problem", str(caught.exception))
        self.assertEqual(post.call_count, 1)

    def test_timeout_and_network_problems(self, _today):
        with with_keys("k1"):
            with mock.patch("trips.ai.requests.post", side_effect=requests.Timeout()):
                with self.assertRaises(ai.TripAIError) as caught:
                    ai.parse_trip_request("5 days in Tokyo")
                self.assertEqual(caught.exception.status, 504)
            with mock.patch("trips.ai.requests.post", side_effect=requests.ConnectionError()):
                with self.assertRaises(ai.TripAIError) as caught:
                    ai.parse_trip_request("5 days in Tokyo")
                self.assertIn("internet", str(caught.exception))

    def test_garbage_answers_are_handled(self, _today):
        broken = mock.Mock(status_code=200)
        broken.json.return_value = {"candidates": []}
        for response in (fake_response(raw_text="not json at all"), broken):
            with self.subTest(response=response):
                with with_keys("k1"), mock.patch("trips.ai.requests.post", return_value=response):
                    with self.assertRaises(ai.TripAIError):
                        ai.parse_trip_request("5 days in Tokyo")

    def test_model_can_be_changed_in_env(self, _today):
        with with_keys("k1"), mock.patch.dict(os.environ, {"GEMINI_MODEL": "my-model"}), \
                mock.patch("trips.ai.requests.post", return_value=fake_response()) as post:
            ai.parse_trip_request("5 days in Tokyo")
        self.assertIn("my-model", post.call_args.args[0])


class AIViewTests(TestCase):
    URL = "/trips/ai-fill/"

    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(username="a@example.com", email="a@example.com", password="Str0ng!pass92x")
        self.client.force_login(self.user)

    def post(self, text="5 days in Tokyo", raw=None):
        body = raw if raw is not None else json.dumps({"text": text})
        return self.client.post(self.URL, body, content_type="application/json")

    def test_needs_login_and_post(self):
        self.client.logout()
        response = self.post()
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.URL).status_code, 405)

    def test_success_returns_form_values_and_saves_nothing(self):
        with with_keys("k1"), mock.patch("trips.ai.requests.post", return_value=fake_response()):
            response = self.post()
        body = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["trip"]["destination"], "Tokyo")
        self.assertEqual(Trip.objects.count(), 0)

    def test_errors_are_json_with_the_right_status(self):
        with with_keys(""):
            response = self.post()
        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.json()["ok"])
        self.assertTrue(response.json()["error"])

        self.assertEqual(self.post(text="hi").status_code, 400)
        self.assertEqual(self.post(raw="not json").status_code, 400)
        self.assertEqual(self.post(raw="[1, 2]").status_code, 400)  # JSON, but not an object

        with with_keys("k1"), mock.patch("trips.ai.requests.post", return_value=fake_response(429)):
            self.assertEqual(self.post().status_code, 429)

    def test_hourly_limit_protects_the_quota(self):
        from . import ai_views
        with with_keys("k1"), mock.patch("trips.ai.requests.post", return_value=fake_response()) as post:
            for _ in range(ai_views.HOURLY_LIMIT):
                self.assertEqual(self.post().status_code, 200)
            blocked = self.post()
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(post.call_count, ai_views.HOURLY_LIMIT)  # the blocked one never called the AI

    def test_limit_is_per_user_and_ignores_empty_input(self):
        from . import ai_views
        for _ in range(ai_views.HOURLY_LIMIT + 5):
            self.assertEqual(self.post(text="").status_code, 400)  # does not use up the limit
        other = User.objects.create_user(username="b@example.com", email="b@example.com", password="Str0ng!pass92x")
        cache.set(f"trip-ai-fill:{self.user.pk}", ai_views.HOURLY_LIMIT, 3600)
        self.client.force_login(other)
        with with_keys("k1"), mock.patch("trips.ai.requests.post", return_value=fake_response()):
            self.assertEqual(self.post().status_code, 200)

    def test_new_trip_page_shows_the_ai_box_but_edit_page_does_not(self):
        trip = Trip.objects.create(owner=self.user, title="t", destination="d",
                                   start_date=date(2027, 1, 1), end_date=date(2027, 1, 2))
        self.assertContains(self.client.get("/trips/new/"), "data-ai-fill")
        self.assertNotContains(self.client.get(f"/trips/{trip.pk}/edit/"), "data-ai-fill")

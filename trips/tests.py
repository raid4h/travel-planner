# =====================================================================
# File: trips/tests.py
# Purpose: Automatic tests for the trips app. Run them with:
#              python manage.py test trips
#          Every test starts with an empty database, so your real
#          trips and accounts are never touched.
# Contains:
#   - TripModelTests:    status, duration, Trip.clean(), database rules
#   - TripFormTests:     the create/edit form and the interest tags
#   - TripPageTests:     list, create, detail, edit, delete, archive
#                        pages, including "other people's trips give 404"
#   - TripAPITests:      the JSON API at /api/trips/
#   - AIPreferencesTests: trips.services.build_ai_preferences()
# =====================================================================

import json
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APITestCase

from .forms import TripForm
from .models import Trip
from .services import build_ai_preferences

User = get_user_model()


def make_user(email="alex@example.com"):
    return User.objects.create_user(username=email, email=email, password="Str0ng!pass92x")


def today():
    return timezone.localdate()  # the same "today" the app uses


def make_trip(owner, title="Tokyo", start=5, end=8, **extra):
    """A trip that starts `start` days from today and ends `end` days from today."""
    fields = {
        "destination": "Tokyo",
        "start_date": today() + timedelta(days=start),
        "end_date": today() + timedelta(days=end),
    }
    fields.update(extra)
    return Trip.objects.create(owner=owner, title=title, **fields)


def trip_form_data(**overrides):
    """Data as the browser would send it for the create/edit form."""
    data = {
        "title": "Summer in Tokyo",
        "destination": "Tokyo",
        "country": "Japan",
        "start_date": str(today() + timedelta(days=10)),
        "end_date": str(today() + timedelta(days=14)),
        "travelers": 2,
        "travel_style": "balanced",
        "interests": "Food, Museums",
        "budget": "1500",
        "currency": "usd",
        "notes": "",
    }
    data.update(overrides)
    return data


# ---------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------
class TripModelTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def test_duration_counts_both_days(self):
        self.assertEqual(make_trip(self.user, start=0, end=0).duration_days, 1)
        self.assertEqual(make_trip(self.user, start=0, end=4).duration_days, 5)

    def test_status_is_worked_out_from_the_dates(self):
        self.assertEqual(make_trip(self.user, start=3, end=6).status, "upcoming")
        self.assertEqual(make_trip(self.user, start=-1, end=1).status, "ongoing")
        self.assertEqual(make_trip(self.user, start=0, end=0).status, "ongoing")
        self.assertEqual(make_trip(self.user, start=-9, end=-5).status, "completed")

    def test_defaults(self):
        trip = make_trip(self.user)
        self.assertEqual(trip.travelers, 1)
        self.assertEqual(trip.travel_style, "balanced")
        self.assertEqual(trip.currency, "USD")
        self.assertEqual(trip.budget, 0)
        self.assertEqual(trip.interests, [])
        self.assertFalse(trip.is_archived)

    def test_trips_are_ordered_by_start_date(self):
        later = make_trip(self.user, "Later", start=20, end=22)
        sooner = make_trip(self.user, "Sooner", start=2, end=3)
        self.assertEqual(list(Trip.objects.all()), [sooner, later])

    def test_deleting_the_user_deletes_their_trips(self):
        make_trip(self.user)
        self.user.delete()
        self.assertEqual(Trip.objects.count(), 0)

    def test_clean_rejects_end_before_start(self):
        trip = Trip(owner=self.user, title="x", destination="y",
                    start_date=today(), end_date=today() - timedelta(days=1))
        with self.assertRaises(ValidationError) as caught:
            trip.clean()
        self.assertIn("end_date", caught.exception.message_dict)

    def test_clean_tidies_interests_and_currency(self):
        trip = Trip(owner=self.user, title="x", destination="y", start_date=today(),
                    end_date=today(), interests=[" Food ", "food", "", "Museums"],
                    currency=" eur ")
        trip.clean()
        self.assertEqual(trip.interests, ["Food", "Museums"])
        self.assertEqual(trip.currency, "EUR")

    def test_clean_limits_the_number_and_length_of_interests(self):
        base = dict(owner=self.user, title="x", destination="y",
                    start_date=today(), end_date=today())
        with self.assertRaises(ValidationError):
            Trip(interests=[f"tag{i}" for i in range(Trip.MAX_INTERESTS + 1)], **base).clean()
        with self.assertRaises(ValidationError):
            Trip(interests=["x" * (Trip.MAX_INTEREST_LENGTH + 1)], **base).clean()
        Trip(interests=[f"tag{i}" for i in range(Trip.MAX_INTERESTS)], **base).clean()  # exactly 15 is fine

    def test_clean_rejects_bad_currency(self):
        for bad in ("US", "USDD", "U1D"):
            with self.subTest(currency=bad):
                trip = Trip(owner=self.user, title="x", destination="y",
                            start_date=today(), end_date=today(), currency=bad)
                with self.assertRaises(ValidationError):
                    trip.clean()

    def test_database_itself_refuses_bad_rows(self):
        """Even code that skips clean() cannot save an impossible trip."""
        bad_rows = [
            dict(start_date=today(), end_date=today() - timedelta(days=1)),
            dict(start_date=today(), end_date=today(), travelers=0),
            dict(start_date=today(), end_date=today(), budget=Decimal("-1")),
        ]
        for row in bad_rows:
            with self.subTest(row=row):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    Trip.objects.create(owner=self.user, title="x", destination="y", **row)


# ---------------------------------------------------------------------
# Form
# ---------------------------------------------------------------------
class TripFormTests(TestCase):
    def test_valid_form_tidies_the_data(self):
        form = TripForm(trip_form_data(interests="Street food,  museums , STREET FOOD,,", currency="usd"))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["interests"], ["Street food", "museums"])
        self.assertEqual(form.cleaned_data["currency"], "USD")

    def test_country_notes_and_interests_are_optional(self):
        form = TripForm(trip_form_data(country="", notes="", interests=""))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["interests"], [])

    def test_required_fields(self):
        form = TripForm({})
        self.assertFalse(form.is_valid())
        for name in ("title", "destination", "start_date", "end_date"):
            self.assertIn(name, form.errors)

    def test_bad_values_are_rejected(self):
        cases = {
            "end date before start": ({"end_date": str(today() - timedelta(days=30))}, "end_date"),
            "zero travelers": ({"travelers": 0}, "travelers"),
            "negative budget": ({"budget": "-5"}, "budget"),
            "bad currency": ({"currency": "US1"}, "currency"),
            "16 interests": ({"interests": ",".join(f"t{i}" for i in range(16))}, "interests"),
            "unknown style": ({"travel_style": "fancy"}, "travel_style"),
        }
        for name, (overrides, field) in cases.items():
            with self.subTest(case=name):
                form = TripForm(trip_form_data(**overrides))
                self.assertFalse(form.is_valid())
                self.assertIn(field, form.errors)

    def test_owner_is_not_a_form_field(self):
        self.assertNotIn("owner", TripForm().fields)

    def test_editing_shows_saved_interests_as_text(self):
        trip = make_trip(make_user(), interests=["Food", "Museums"])
        self.assertEqual(TripForm(instance=trip).initial["interests"], "Food, Museums")

    def test_suggested_interests_are_available(self):
        self.assertIn("Food", TripForm().suggested_interests)


# ---------------------------------------------------------------------
# Web pages
# ---------------------------------------------------------------------
class TripPageTests(TestCase):
    def setUp(self):
        self.user = make_user("alex@example.com")
        self.other = make_user("sam@example.com")
        self.client.force_login(self.user)

    def titles(self, query=""):
        response = self.client.get("/trips/" + query)
        self.assertEqual(response.status_code, 200)
        return sorted(t.title for t in response.context["trips"])

    # --- must be logged in ------------------------------------------
    def test_every_page_needs_login(self):
        trip = make_trip(self.user)
        self.client.logout()
        for method, url in [
            ("get", "/trips/"), ("get", "/trips/new/"), ("post", "/trips/new/"),
            ("get", f"/trips/{trip.pk}/"), ("get", f"/trips/{trip.pk}/edit/"),
            ("get", f"/trips/{trip.pk}/delete/"), ("post", f"/trips/{trip.pk}/delete/"),
            ("post", f"/trips/{trip.pk}/archive/"),
        ]:
            with self.subTest(url=url, method=method):
                response = getattr(self.client, method)(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn("/accounts/login/", response["Location"])
        self.assertTrue(Trip.objects.filter(pk=trip.pk).exists())

    # --- list --------------------------------------------------------
    def test_list_shows_only_my_trips(self):
        make_trip(self.user, "Mine")
        make_trip(self.other, "Theirs")
        self.assertEqual(self.titles(), ["Mine"])

    def test_list_tabs(self):
        make_trip(self.user, "Up", start=5, end=8)
        make_trip(self.user, "On", start=-1, end=1)
        make_trip(self.user, "Done", start=-9, end=-5)
        make_trip(self.user, "Old", start=-90, end=-80, is_archived=True)
        self.assertEqual(self.titles(), ["Done", "On", "Up"])           # archived hidden
        self.assertEqual(self.titles("?filter=upcoming"), ["Up"])
        self.assertEqual(self.titles("?filter=ongoing"), ["On"])
        self.assertEqual(self.titles("?filter=completed"), ["Done"])
        self.assertEqual(self.titles("?filter=archived"), ["Old"])
        self.assertEqual(self.titles("?filter=nonsense"), ["Done", "On", "Up"])

    def test_list_tab_counts(self):
        make_trip(self.user, "Up", start=5, end=8)
        make_trip(self.user, "On", start=-1, end=1)
        make_trip(self.user, "Old", start=-90, end=-80, is_archived=True)
        make_trip(self.other, "Theirs")
        response = self.client.get("/trips/")
        counts = {key: n for key, _label, n in response.context["filters"]}
        self.assertEqual(counts, {"all": 2, "upcoming": 1, "ongoing": 1, "completed": 0, "archived": 1})
        self.assertEqual(response.context["total_trips"], 3)

    def test_list_search(self):
        make_trip(self.user, "Beach week", destination="Cox's Bazar", country="Bangladesh")
        make_trip(self.user, "City break", destination="Oslo", country="Norway")
        self.assertEqual(self.titles("?q=beach"), ["Beach week"])
        self.assertEqual(self.titles("?q=OSLO"), ["City break"])
        self.assertEqual(self.titles("?q=norway"), ["City break"])
        self.assertEqual(self.titles("?q=zzz"), [])

    def test_new_user_has_no_trips(self):
        response = self.client.get("/trips/")
        self.assertEqual(response.context["total_trips"], 0)

    # --- create ------------------------------------------------------
    def test_create_page_loads(self):
        response = self.client.get("/trips/new/")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["is_edit"])

    def test_create_saves_the_trip_for_me(self):
        response = self.client.post("/trips/new/", trip_form_data())
        trip = Trip.objects.get()
        self.assertRedirects(response, f"/trips/{trip.pk}/", fetch_redirect_response=False)
        self.assertEqual(trip.owner, self.user)
        self.assertEqual(trip.interests, ["Food", "Museums"])
        self.assertEqual(trip.currency, "USD")

    def test_create_cannot_assign_another_owner(self):
        self.client.post("/trips/new/", trip_form_data(owner=self.other.pk))
        self.assertEqual(Trip.objects.get().owner, self.user)

    def test_create_with_bad_data_shows_errors_and_saves_nothing(self):
        response = self.client.post(
            "/trips/new/", trip_form_data(end_date=str(today() - timedelta(days=30)))
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("end_date", response.context["form"].errors)
        self.assertEqual(Trip.objects.count(), 0)

    # --- detail ------------------------------------------------------
    def test_detail_of_my_trip(self):
        trip = make_trip(self.user)
        response = self.client.get(f"/trips/{trip.pk}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["trip"], trip)

    def test_detail_of_archived_trip_still_opens(self):
        trip = make_trip(self.user, is_archived=True)
        self.assertEqual(self.client.get(f"/trips/{trip.pk}/").status_code, 200)

    def test_other_peoples_trips_give_404_everywhere(self):
        theirs = make_trip(self.other, "Theirs")
        for method, url in [
            ("get", f"/trips/{theirs.pk}/"), ("get", f"/trips/{theirs.pk}/edit/"),
            ("post", f"/trips/{theirs.pk}/edit/"), ("get", f"/trips/{theirs.pk}/delete/"),
            ("post", f"/trips/{theirs.pk}/delete/"), ("post", f"/trips/{theirs.pk}/archive/"),
        ]:
            with self.subTest(url=url, method=method):
                data = trip_form_data(title="Hacked") if "edit" in url else None
                self.assertEqual(getattr(self.client, method)(url, data).status_code, 404)
        theirs.refresh_from_db()
        self.assertEqual(theirs.title, "Theirs")
        self.assertFalse(theirs.is_archived)

    def test_unknown_trip_gives_404(self):
        self.assertEqual(self.client.get("/trips/99999/").status_code, 404)

    # --- edit --------------------------------------------------------
    def test_edit_page_is_prefilled(self):
        trip = make_trip(self.user, interests=["Food", "Museums"])
        response = self.client.get(f"/trips/{trip.pk}/edit/")
        self.assertTrue(response.context["is_edit"])
        self.assertEqual(response.context["form"].initial["interests"], "Food, Museums")

    def test_edit_saves_changes(self):
        trip = make_trip(self.user)
        response = self.client.post(
            f"/trips/{trip.pk}/edit/", trip_form_data(title="Renamed", interests="Hiking")
        )
        self.assertRedirects(response, f"/trips/{trip.pk}/", fetch_redirect_response=False)
        trip.refresh_from_db()
        self.assertEqual((trip.title, trip.interests, trip.owner), ("Renamed", ["Hiking"], self.user))

    def test_edit_with_bad_data_changes_nothing(self):
        trip = make_trip(self.user, "Original")
        response = self.client.post(f"/trips/{trip.pk}/edit/", trip_form_data(title="", travelers=0))
        self.assertEqual(response.status_code, 200)
        trip.refresh_from_db()
        self.assertEqual(trip.title, "Original")

    # --- delete ------------------------------------------------------
    def test_delete_page_asks_first_and_deletes_nothing(self):
        trip = make_trip(self.user)
        response = self.client.get(f"/trips/{trip.pk}/delete/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Trip.objects.filter(pk=trip.pk).exists())

    def test_delete_removes_the_trip(self):
        trip = make_trip(self.user)
        response = self.client.post(f"/trips/{trip.pk}/delete/")
        self.assertRedirects(response, "/trips/", fetch_redirect_response=False)
        self.assertFalse(Trip.objects.filter(pk=trip.pk).exists())

    # --- archive -----------------------------------------------------
    def test_archive_and_restore(self):
        trip = make_trip(self.user)
        response = self.client.post(f"/trips/{trip.pk}/archive/")
        self.assertRedirects(response, "/trips/", fetch_redirect_response=False)
        trip.refresh_from_db()
        self.assertTrue(trip.is_archived)

        response = self.client.post(f"/trips/{trip.pk}/archive/")
        self.assertRedirects(response, f"/trips/{trip.pk}/", fetch_redirect_response=False)
        trip.refresh_from_db()
        self.assertFalse(trip.is_archived)

    def test_archive_needs_post(self):
        trip = make_trip(self.user)
        self.assertEqual(self.client.get(f"/trips/{trip.pk}/archive/").status_code, 405)
        trip.refresh_from_db()
        self.assertFalse(trip.is_archived)


# ---------------------------------------------------------------------
# JSON API
# ---------------------------------------------------------------------
class TripAPITests(APITestCase):
    def setUp(self):
        self.user = make_user("alex@example.com")
        self.other = make_user("sam@example.com")
        self.client.force_authenticate(self.user)

    def payload(self, **overrides):
        data = {
            "title": "Oslo",
            "destination": "Oslo",
            "start_date": str(today() + timedelta(days=10)),
            "end_date": str(today() + timedelta(days=12)),
        }
        data.update(overrides)
        return data

    def titles(self, query=""):
        response = self.client.get("/api/trips/" + query)
        self.assertEqual(response.status_code, 200)
        return sorted(t["title"] for t in response.json())

    def test_anonymous_users_are_refused(self):
        trip = make_trip(self.user)
        self.client.force_authenticate(None)
        for method, url in [
            ("get", "/api/trips/"), ("post", "/api/trips/"),
            ("get", f"/api/trips/{trip.pk}/"), ("delete", f"/api/trips/{trip.pk}/"),
            ("post", f"/api/trips/{trip.pk}/archive/"),
        ]:
            with self.subTest(url=url, method=method):
                self.assertEqual(getattr(self.client, method)(url).status_code, 403)
        self.assertTrue(Trip.objects.filter(pk=trip.pk).exists())

    def test_list_shows_only_my_trips(self):
        make_trip(self.user, "Mine")
        make_trip(self.other, "Theirs")
        self.assertEqual(self.titles(), ["Mine"])

    def test_list_filters_and_search(self):
        make_trip(self.user, "Up", start=5, end=8, destination="Paris")
        make_trip(self.user, "On", start=-1, end=1, destination="Rome")
        make_trip(self.user, "Done", start=-9, end=-5)
        make_trip(self.user, "Old", start=-90, end=-80, is_archived=True)
        self.assertEqual(self.titles(), ["Done", "On", "Up"])
        self.assertEqual(self.titles("?filter=upcoming"), ["Up"])
        self.assertEqual(self.titles("?filter=ongoing"), ["On"])
        self.assertEqual(self.titles("?filter=completed"), ["Done"])
        self.assertEqual(self.titles("?filter=archived"), ["Old"])
        self.assertEqual(self.titles("?q=rom"), ["On"])

    def test_create(self):
        response = self.client.post(
            "/api/trips/", self.payload(interests=["Food", "food", " Museums "], currency="nok"),
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["owner"], self.user.pk)
        self.assertEqual(body["interests"], ["Food", "Museums"])
        self.assertEqual(body["currency"], "NOK")
        self.assertEqual(body["status"], "upcoming")
        self.assertEqual(body["duration_days"], 3)

    def test_create_ignores_owner_status_and_other_protected_fields(self):
        response = self.client.post(
            "/api/trips/",
            self.payload(owner=self.other.pk, status="completed", id=999, duration_days=50),
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        trip = Trip.objects.get()
        self.assertEqual(trip.owner, self.user)
        self.assertNotEqual(trip.pk, 999)
        self.assertEqual(response.json()["status"], "upcoming")
        self.assertEqual(response.json()["duration_days"], 3)

    def test_create_with_bad_data(self):
        bad = {
            "end before start": (self.payload(end_date=str(today())), "end_date"),
            "zero travelers": (self.payload(travelers=0), "travelers"),
            "negative budget": (self.payload(budget="-1"), "budget"),
            "bad currency": (self.payload(currency="US1"), "currency"),
            "16 interests": (self.payload(interests=[f"t{i}" for i in range(16)]), "interests"),
            "missing title": ({k: v for k, v in self.payload().items() if k != "title"}, "title"),
        }
        for name, (data, field) in bad.items():
            with self.subTest(case=name):
                response = self.client.post("/api/trips/", data, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json())
        self.assertEqual(Trip.objects.count(), 0)

    def test_retrieve_my_trip(self):
        trip = make_trip(self.user, "Mine", interests=["Food"])
        body = self.client.get(f"/api/trips/{trip.pk}/").json()
        self.assertEqual((body["title"], body["interests"]), ("Mine", ["Food"]))

    def test_other_peoples_trips_give_404(self):
        theirs = make_trip(self.other, "Theirs")
        url = f"/api/trips/{theirs.pk}/"
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.patch(url, {"title": "x"}, format="json").status_code, 404)
        self.assertEqual(self.client.put(url, self.payload(), format="json").status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 404)
        self.assertEqual(self.client.post(url + "archive/").status_code, 404)
        theirs.refresh_from_db()
        self.assertEqual(theirs.title, "Theirs")
        self.assertFalse(theirs.is_archived)

    def test_patch_changes_only_what_was_sent(self):
        trip = make_trip(self.user, "Keep", notes="old")
        response = self.client.patch(f"/api/trips/{trip.pk}/", {"notes": "new"}, format="json")
        self.assertEqual(response.status_code, 200)
        trip.refresh_from_db()
        self.assertEqual((trip.title, trip.notes), ("Keep", "new"))

    def test_patch_dates_are_checked_against_the_saved_dates(self):
        trip = make_trip(self.user, start=5, end=8)
        response = self.client.patch(
            f"/api/trips/{trip.pk}/", {"end_date": str(today())}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("end_date", response.json())

    def test_put_replaces_the_trip(self):
        trip = make_trip(self.user, "Before")
        response = self.client.put(f"/api/trips/{trip.pk}/", self.payload(title="After"), format="json")
        self.assertEqual(response.status_code, 200)
        trip.refresh_from_db()
        self.assertEqual((trip.title, trip.owner), ("After", self.user))

    def test_delete(self):
        trip = make_trip(self.user)
        self.assertEqual(self.client.delete(f"/api/trips/{trip.pk}/").status_code, 204)
        self.assertFalse(Trip.objects.filter(pk=trip.pk).exists())

    def test_archive_and_unarchive(self):
        trip = make_trip(self.user, "Box")
        response = self.client.post(f"/api/trips/{trip.pk}/archive/")
        self.assertEqual((response.status_code, response.json()["is_archived"]), (200, True))
        self.assertNotIn("Box", self.titles())
        self.assertIn("Box", self.titles("?filter=archived"))
        # an archived trip can still be fetched by its id
        self.assertEqual(self.client.get(f"/api/trips/{trip.pk}/").status_code, 200)

        response = self.client.post(f"/api/trips/{trip.pk}/unarchive/")
        self.assertEqual((response.status_code, response.json()["is_archived"]), (200, False))
        self.assertIn("Box", self.titles())

    def test_archive_twice_is_harmless(self):
        trip = make_trip(self.user)
        self.client.post(f"/api/trips/{trip.pk}/archive/")
        response = self.client.post(f"/api/trips/{trip.pk}/archive/")
        self.assertTrue(response.json()["is_archived"])


# ---------------------------------------------------------------------
# build_ai_preferences
# ---------------------------------------------------------------------
class AIPreferencesTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def test_full_trip(self):
        trip = Trip.objects.create(
            owner=self.user, title="Tokyo", destination="Tokyo", country="Japan",
            start_date=today(), end_date=today() + timedelta(days=4), travelers=2,
            travel_style="adventure", interests=["Food", "Museums"],
            budget=Decimal("1500"), currency="USD", notes="Window seat",
        )
        prefs = build_ai_preferences(trip)
        self.assertEqual(prefs["location"], "Tokyo, Japan")
        self.assertEqual(prefs["duration_days"], 5)
        self.assertEqual(prefs["travelers"], 2)
        self.assertEqual(prefs["travel_style"], "adventure")
        self.assertEqual(prefs["travel_style_label"], "Adventure")
        self.assertEqual(prefs["interests"], ["Food", "Museums"])
        self.assertEqual(prefs["start_date"], str(today()))
        self.assertEqual(
            prefs["budget"],
            {"has_budget": True, "total": 1500.0, "currency": "USD",
             "per_day": 300.0, "per_person_per_day": 150.0},
        )
        self.assertEqual(prefs["notes"], "Window seat")

    def test_trip_without_country_budget_or_interests(self):
        prefs = build_ai_preferences(make_trip(self.user, destination="Oslo", start=0, end=0))
        self.assertEqual(prefs["location"], "Oslo")
        self.assertFalse(prefs["budget"]["has_budget"])
        self.assertIsNone(prefs["budget"]["per_day"])  # no dividing by zero
        self.assertEqual(prefs["interests"], [])

    def test_long_notes_are_shortened(self):
        prefs = build_ai_preferences(make_trip(self.user, notes="n" * 5000))
        self.assertEqual(len(prefs["notes"]), 1000)

    def test_result_can_be_turned_into_json(self):
        prefs = build_ai_preferences(make_trip(self.user, budget=Decimal("99.50")))
        self.assertEqual(json.loads(json.dumps(prefs))["trip_id"], prefs["trip_id"])
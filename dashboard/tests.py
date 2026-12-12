from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from budget.models import Expense
from destinations.models import Destination
from itinerary.models import AIPlan, ItineraryItem
from trips.models import Trip

from .services import (
    get_dashboard_chart_data,
    get_dashboard_overview,
    get_itinerary_status,
)

User = get_user_model()


class DashboardTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alimul_dash", password="password123")
        today = timezone.localdate()

        self.ongoing_trip = Trip.objects.create(
            owner=self.user,
            title="Current Kyoto Trip",
            destination="Kyoto",
            country="Japan",
            start_date=today - timedelta(days=1),
            end_date=today + timedelta(days=3),
            travelers=2,
            budget=Decimal("2000.00"),
            currency="USD",
        )
        self.upcoming_trip = Trip.objects.create(
            owner=self.user,
            title="Upcoming Bali Escape",
            destination="Bali",
            country="Indonesia",
            start_date=today + timedelta(days=20),
            end_date=today + timedelta(days=27),
            travelers=1,
            budget=Decimal("1500.00"),
            currency="USD",
        )
        Expense.objects.create(
            trip=self.ongoing_trip,
            title="Kyoto Ryokan",
            category=Expense.Category.ACCOMMODATION,
            amount=Decimal("600.00"),
        )
        Expense.objects.create(
            trip=self.ongoing_trip,
            title="Matcha Tasting",
            category=Expense.Category.FOOD,
            amount=Decimal("50.00"),
        )

    def test_dashboard_overview_and_stats(self):
        overview = get_dashboard_overview(self.user)
        stats = overview["stats"]

        self.assertEqual(stats["total_trips"], 2)
        self.assertEqual(stats["ongoing_count"], 1)
        self.assertEqual(stats["upcoming_count"], 1)
        self.assertEqual(stats["total_budget"], Decimal("3500.00"))
        self.assertEqual(stats["total_spent"], Decimal("650.00"))
        self.assertEqual(stats["total_remaining"], Decimal("2850.00"))
        self.assertEqual(len(overview["recent_expenses"]), 2)

    def test_dashboard_chart_data(self):
        charts = get_dashboard_chart_data(self.user)
        self.assertTrue(charts["category_chart"]["has_data"])
        self.assertTrue(charts["trip_budget_chart"]["has_data"])
        self.assertEqual(len(charts["trip_budget_chart"]["labels"]), 2)

    def test_dashboard_page_and_stats_api(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse("dashboard:home"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Current Kyoto Trip")
        self.assertContains(resp, "Upcoming Bali Escape")
        self.assertNotContains(resp, "Explore Destinations")
        self.assertNotContains(resp, "+ New Trip")

        api_resp = self.client.get(reverse("dashboard:api_stats"))
        self.assertEqual(api_resp.status_code, 200)
        self.assertEqual(api_resp.json()["stats"]["total_spent"], "650.00")

    def test_itinerary_status_uses_ai_plans_directly(self):
        # 1. No AIPlan yet
        self.assertEqual(
            get_itinerary_status(self.ongoing_trip),
            {"has_itinerary": False, "count": 0, "label": "Not Generated"},
        )

        # 2. Draft AIPlan
        draft_plan = AIPlan.objects.create(
            trip=self.ongoing_trip,
            status=AIPlan.Status.DRAFT,
        )
        self.assertEqual(
            get_itinerary_status(self.ongoing_trip),
            {"has_itinerary": False, "count": 1, "label": "Draft"},
        )

        # 3. Generated AIPlan with items (also verifies overview expense sums remain exact)
        gen_plan = AIPlan.objects.create(
            trip=self.ongoing_trip,
            status=AIPlan.Status.GENERATED,
        )
        ItineraryItem.objects.create(
            ai_plan=gen_plan,
            day_number=1,
            time_block="Morning",
            title="Fushimi Inari Shrine",
            activity_type=ItineraryItem.ActivityType.SIGHTSEEING,
            estimated_cost=Decimal("25.00"),
            order=0,
        )
        self.assertEqual(
            get_itinerary_status(self.ongoing_trip),
            {"has_itinerary": True, "count": 1, "label": "AI Plan Ready"},
        )

        overview = get_dashboard_overview(self.user)
        self.assertEqual(overview["stats"]["total_spent"], Decimal("650.00"))
        self.assertEqual(overview["ongoing_trips"][0]["expense_count"], 2)
        self.assertEqual(
            overview["ongoing_trips"][0]["itinerary_status"],
            {"has_itinerary": True, "count": 1, "label": "AI Plan Ready"},
        )
        self.assertEqual(
            overview["upcoming_trips"][0]["itinerary_status"],
            {"has_itinerary": False, "count": 0, "label": "Not Generated"},
        )
        draft_plan.delete()

    def test_dashboard_handles_trip_without_country(self):
        today = timezone.localdate()
        Trip.objects.create(
            owner=self.user,
            title="Solo Oslo",
            destination="Oslo",
            country="",
            start_date=today + timedelta(days=10),
            end_date=today + timedelta(days=13),
            travelers=1,
            currency="USD",
        )
        self.client.force_login(self.user)
        resp = self.client.get(reverse("dashboard:home"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Oslo</p>")
        self.assertNotContains(resp, "Oslo, </p>")

    def test_dashboard_weather_card_and_destination_priority(self):
        other_user = User.objects.create_user(
            username="other_dash", password="password123"
        )
        Destination.objects.create(
            owner=other_user,
            name="Secret Island",
            country="Fiji",
            latitude=-17.7,
            longitude=178.0,
        )

        self.client.force_login(self.user)
        empty_resp = self.client.get(reverse("dashboard:home"))
        self.assertEqual(empty_resp.status_code, 200)
        self.assertContains(empty_resp, "Weather forecast")
        self.assertContains(empty_resp, "+ Search &amp; Save Destination")
        self.assertContains(empty_resp, "js/weather.js")
        self.assertContains(empty_resp, "chart.umd.min.js")

        standalone_dest = Destination.objects.create(
            owner=self.user,
            name="Paris",
            country="France",
            latitude=48.8566,
            longitude=2.3522,
        )
        upcoming_dest = Destination.objects.create(
            owner=self.user,
            trip=self.upcoming_trip,
            name="Bali",
            country="Indonesia",
            latitude=-8.4095,
            longitude=115.1889,
        )
        ongoing_dest = Destination.objects.create(
            owner=self.user,
            trip=self.ongoing_trip,
            name="Kyoto",
            country="Japan",
            latitude=35.0116,
            longitude=135.7681,
        )

        overview = get_dashboard_overview(self.user)
        dest_ids = [d["id"] for d in overview["saved_destinations"]]
        self.assertEqual(
            dest_ids,
            [ongoing_dest.id, upcoming_dest.id, standalone_dest.id],
        )

        resp = self.client.get(reverse("dashboard:home"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'id="dashboard-weather-select"')
        self.assertContains(resp, "Kyoto, Japan — Current Kyoto Trip")
        self.assertContains(resp, "Bali, Indonesia — Upcoming Bali Escape")
        self.assertNotContains(resp, "Secret Island")

    def test_dashboard_multi_currency_conversion_in_kpis_and_charts(self):
        today = timezone.localdate()
        bdt_trip = Trip.objects.create(
            owner=self.user,
            title="Chittagong Tour",
            destination="Chittagong",
            country="Bangladesh",
            start_date=today + timedelta(days=30),
            end_date=today + timedelta(days=35),
            travelers=2,
            budget=Decimal("12200.00"),
            currency="BDT",
        )
        Expense.objects.create(
            trip=bdt_trip,
            title="Seafood Lunch",
            category=Expense.Category.FOOD,
            amount=Decimal("6100.00"),
        )

        with patch("destinations.services.currency.usd_to", return_value=122.0):
            overview = get_dashboard_overview(self.user)
            stats = overview["stats"]
            # 2000 USD + 1500 USD + (12200 BDT / 122 = 100 USD) = 3600.00 USD
            self.assertTrue(stats["has_non_usd"])
            self.assertEqual(stats["total_budget"], Decimal("3600.00"))
            # 650 USD + (6100 BDT / 122 = 50 USD) = 700.00 USD
            self.assertEqual(stats["total_spent"], Decimal("700.00"))
            self.assertEqual(stats["total_remaining"], Decimal("2900.00"))

            charts = get_dashboard_chart_data(self.user)
            self.assertEqual(charts["trip_budget_chart"]["budgets"][-1], 100.0)
            self.assertEqual(charts["trip_budget_chart"]["spent"][-1], 50.0)
            # Food category: 50 USD (Kyoto) + 50 USD (Chittagong converted) = 100.0 USD
            food_idx = charts["category_chart"]["labels"].index("Food")
            self.assertEqual(charts["category_chart"]["values"][food_idx], 100.0)

        # Offline fallback: if usd_to raises an error, fallback rates still succeed cleanly
        with patch(
            "destinations.services.currency.usd_to",
            side_effect=RuntimeError("Offline"),
        ):
            fallback_overview = get_dashboard_overview(self.user)
            self.assertEqual(fallback_overview["stats"]["total_budget"], Decimal("3600.00"))

        # Filtering stats API by another user's trip returns 404
        other = User.objects.create_user(username="stranger_dash", password="password123")
        other_trip = Trip.objects.create(
            owner=other,
            title="Stranger Trip",
            destination="Paris",
            country="France",
            start_date=today + timedelta(days=2),
            end_date=today + timedelta(days=5),
            travelers=1,
            currency="USD",
        )
        self.client.force_login(self.user)
        bad_filter_resp = self.client.get(
            reverse("dashboard:api_stats") + f"?trip={other_trip.id}"
        )
        self.assertEqual(bad_filter_resp.status_code, 404)

    def test_dashboard_trip_cards_cross_links_and_completed_section(self):
        today = timezone.localdate()
        done_trip = Trip.objects.create(
            owner=self.user,
            title="Finished Hanoi Trip",
            destination="Hanoi",
            country="Vietnam",
            start_date=today - timedelta(days=20),
            end_date=today - timedelta(days=15),
            travelers=1,
            budget=Decimal("800.00"),
            currency="USD",
        )

        self.client.force_login(self.user)
        resp = self.client.get(reverse("dashboard:home"))
        self.assertEqual(resp.status_code, 200)

        # Completed trips are shown even though ongoing + upcoming trips exist
        self.assertContains(resp, "Completed Trips")
        self.assertContains(resp, "Finished Hanoi Trip")

        # Every card links to Trip Details, AI Itinerary, Destinations (?trip=) and Budget
        for trip in (self.ongoing_trip, self.upcoming_trip, done_trip):
            self.assertContains(resp, reverse("trips:detail", kwargs={"pk": trip.id}))
            self.assertContains(resp, f"{reverse('destination-page')}?trip={trip.id}")
            self.assertContains(
                resp, reverse("budget:expense_list", kwargs={"trip_id": trip.id})
            )
        self.assertContains(resp, reverse("itinerary:planner"))
        self.assertContains(resp, "Trip Details")
        self.assertContains(resp, "Destinations")
        self.assertContains(resp, 'id="dashboard-scope-filter"')
        self.assertContains(resp, 'id="currUSD"')
        self.assertContains(resp, 'id="currBDT"')
        self.assertContains(resp, 'id="completedTripsToggle"')
        self.assertContains(resp, 'id="ongoingTripsCarousel"')
        self.assertContains(resp, 'id="upcomingTripsCarousel"')

    def test_dashboard_focus_scope_api_filters_kpis_and_charts_to_single_trip(self):
        self.client.force_login(self.user)
        with patch("destinations.services.currency.usd_to", return_value=122.0):
            resp = self.client.get(
                f"{reverse('dashboard:api_stats')}?trip={self.ongoing_trip.id}"
            )
            self.assertEqual(resp.status_code, 200)
            payload = resp.json()
            stats = payload["stats"]
            self.assertEqual(stats["total_trips"], 1)
            self.assertEqual(stats["ongoing_count"], 1)
            self.assertEqual(stats["upcoming_count"], 0)
            self.assertEqual(stats["total_budget"], "2000.00")
            self.assertEqual(stats["total_spent"], "650.00")
            self.assertEqual(stats["total_budget_bdt"], "244000.00")
            self.assertEqual(stats["spent_percent"], 32.5)
            self.assertEqual(
                payload["charts"]["trip_budget_chart"]["labels"],
                [self.ongoing_trip.title],
            )

    def test_dashboard_overview_query_count_stays_constant_as_trips_scale(self):
        today = timezone.localdate()
        with patch("destinations.services.currency.usd_to", return_value=122.0):
            # Baseline query count with 2 trips (including evaluating lazy recent_expenses queryset):
            # 1: Trips + Coalesce(Sum/Count), 2: prefetch ai_plans, 3: destinations select_related(trip), 4: recent_expenses select_related(trip)
            with self.assertNumQueries(4):
                base_overview = get_dashboard_overview(self.user)
                list(base_overview["recent_expenses"])

            # Add 6 more trips with expenses and AIPlan rows — ORM annotations & prefetch keep query count strictly O(1) = 4
            for idx in range(6):
                t = Trip.objects.create(
                    owner=self.user,
                    title=f"Scale Check Trip {idx}",
                    destination="Bangkok",
                    country="Thailand",
                    start_date=today + timedelta(days=idx + 5),
                    end_date=today + timedelta(days=idx + 9),
                    travelers=2,
                    budget=Decimal("1200.00"),
                    currency="USD",
                )
                Expense.objects.create(
                    trip=t,
                    title=f"Street Food {idx}",
                    category=Expense.Category.FOOD,
                    amount=Decimal("45.00"),
                    date=t.start_date,
                )
                AIPlan.objects.create(trip=t, status=AIPlan.Status.GENERATED)

            with self.assertNumQueries(4):
                scaled_overview = get_dashboard_overview(self.user)
                recent_rows = list(scaled_overview["recent_expenses"])
                _ = [r.trip.title for r in recent_rows]
            self.assertEqual(scaled_overview["stats"]["total_trips"], 8)








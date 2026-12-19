import json
import os
from datetime import timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from trips.models import Trip

from .models import AIBudgetProposal, Expense
from .services import (
    GeminiKeyRotator,
    _build_budget_prompt,
    _normalize_ai_proposal,
    apply_ai_proposal,
    get_trip_budget_summary,
    propose_trip_budget_with_ai,
    set_trip_budget,
)

User = get_user_model()


class BudgetAndExpenseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alimul", password="password123")
        self.other_user = User.objects.create_user(username="other", password="password123")
        today = timezone.localdate()
        self.trip = Trip.objects.create(
            owner=self.user,
            title="Tokyo Autumn Adventure",
            destination="Tokyo",
            country="Japan",
            start_date=today + timedelta(days=5),
            end_date=today + timedelta(days=10),
            travelers=2,
            travel_style=Trip.TravelStyle.BALANCED,
            interests=["food", "culture"],
            budget=Decimal("3000.00"),
            currency="USD",
        )
        self.api = APIClient()
        self.api.force_authenticate(user=self.user)

    def test_budget_summary_orm_calculations(self):
        Expense.objects.create(
            trip=self.trip,
            title="Flights",
            category=Expense.Category.TRANSPORT,
            amount=Decimal("1100.00"),
        )
        Expense.objects.create(
            trip=self.trip,
            title="Hotel Shinjuku",
            category=Expense.Category.ACCOMMODATION,
            amount=Decimal("680.00"),
        )
        Expense.objects.create(
            trip=self.trip,
            title="Sushi Dinner",
            category=Expense.Category.FOOD,
            amount=Decimal("120.00"),
        )

        summary = get_trip_budget_summary(self.trip)
        self.assertEqual(summary["total_budget"], Decimal("3000.00"))
        self.assertEqual(summary["total_spent"], Decimal("1900.00"))
        self.assertEqual(summary["remaining_budget"], Decimal("1100.00"))
        self.assertFalse(summary["is_over_budget"])
        self.assertEqual(summary["expense_count"], 3)

    def test_set_budget_and_over_budget_flag(self):
        set_trip_budget(self.trip, "500.00")
        Expense.objects.create(
            trip=self.trip,
            title="Luxury Ryokan",
            category=Expense.Category.ACCOMMODATION,
            amount=Decimal("650.00"),
        )
        summary = get_trip_budget_summary(self.trip)
        self.assertTrue(summary["is_over_budget"])
        self.assertEqual(summary["remaining_budget"], Decimal("-150.00"))
        self.assertEqual(summary["remaining_abs"], Decimal("150.00"))

    def test_expense_crud_and_ownership_protection(self):
        # Create via API
        resp = self.api.post(
            "/api/expenses/",
            {
                "trip": self.trip.id,
                "title": "Bullet Train",
                "category": "transport",
                "amount": "220.00",
                "date": str(self.trip.start_date),
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        exp_id = resp.data["id"]

        # Another user cannot read or delete this expense
        other_api = APIClient()
        other_api.force_authenticate(user=self.other_user)
        forbidden_resp = other_api.delete(f"/api/expenses/{exp_id}/")
        self.assertEqual(forbidden_resp.status_code, 404)

        # Owner can update and delete
        patch_resp = self.api.patch(
            f"/api/expenses/{exp_id}/", {"amount": "250.00"}, format="json"
        )
        self.assertEqual(patch_resp.status_code, 200)
        del_resp = self.api.delete(f"/api/expenses/{exp_id}/")
        self.assertEqual(del_resp.status_code, 204)
        self.assertEqual(self.trip.expenses.count(), 0)

    def test_round_robin_key_rotator_and_429_failover(self):
        rotator = GeminiKeyRotator()
        with patch.dict(os.environ, {"GEMINI_API_KEYS": "keyA, keyB, keyC", "GEMINI_API_KEY": ""}):
            self.assertEqual(rotator.get_ordered_keys_for_request(), ["keyA", "keyB", "keyC"])
            self.assertEqual(rotator.get_ordered_keys_for_request(), ["keyB", "keyC", "keyA"])
            self.assertEqual(rotator.get_ordered_keys_for_request(), ["keyC", "keyA", "keyB"])
            self.assertEqual(rotator.get_ordered_keys_for_request(), ["keyA", "keyB", "keyC"])

        # Test automatic failover when first key hits HTTP 429 rate limit
        rate_limited_resp = MagicMock(status_code=429)
        rate_limited_resp.json.return_value = {"error": {"message": "Quota exceeded"}}

        ai_payload = {
            "summary": "Balanced 6-day Tokyo estimate for 2 travelers.",
            "categories": [
                {"category": "accommodation", "rationale": "5 nights hotel"},
                {"category": "food", "rationale": "Local dining"},
                {"category": "transport", "rationale": "Airport express + transit"},
            ],
            "proposed_expenses": [
                {
                    "title": "Shinjuku Hotel (5 nights)",
                    "category": "accommodation",
                    "amount": 1000,
                    "notes": "Mid-range twin room",
                },
                {
                    "title": "Daily Meals & Street Food",
                    "category": "food",
                    "amount": 500,
                    "notes": "2 travelers",
                },
                {
                    "title": "Narita Express & Metro Passes",
                    "category": "transport",
                    "amount": 900,
                    "notes": "Flights + local rail",
                },
            ],
        }
        ok_resp = MagicMock(status_code=200)
        ok_resp.json.return_value = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"thought": True, "text": "Thinking about Tokyo prices..."},
                            {"text": json.dumps(ai_payload)},
                        ]
                    }
                }
            ]
        }

        with patch.dict(os.environ, {"GEMINI_API_KEYS": "limited_key,working_key", "GEMINI_API_KEY": ""}):
            with patch("budget.services.requests.post", side_effect=[rate_limited_resp, ok_resp]) as mock_post:
                proposal = propose_trip_budget_with_ai(self.trip)
                self.assertEqual(mock_post.call_count, 2)
                self.assertIsNotNone(proposal["id"])
                self.assertEqual(proposal["recommended_total_budget"], "2400.00")
                self.assertEqual(proposal["proposed_items_total"], "2400.00")
                self.assertEqual(len(proposal["proposed_expenses"]), 3)
                self.assertEqual(AIBudgetProposal.objects.filter(trip=self.trip).count(), 1)

                proposal_obj = AIBudgetProposal.objects.get(pk=proposal["id"])
                self.assertFalse(proposal_obj.is_applied)

                # Apply stored proposal from DB
                created = apply_ai_proposal(
                    self.trip,
                    proposal=proposal_obj,
                    apply_budget=True,
                    apply_expenses=True,
                )
                self.trip.refresh_from_db()
                proposal_obj.refresh_from_db()
                self.assertTrue(proposal_obj.is_applied)
                self.assertIsNotNone(proposal_obj.applied_at)
                self.assertEqual(self.trip.budget, Decimal("2400.00"))
                self.assertEqual(len(created), 3)
                self.assertTrue(all(e.is_ai_generated for e in created))

    def test_budget_html_views(self):
        self.client.force_login(self.user)
        url = reverse("budget:expense_list", kwargs={"trip_id": self.trip.id})
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Tokyo Autumn Adventure")

    def test_trip_without_country_in_prompt_and_templates(self):
        today = timezone.localdate()
        no_country_trip = Trip.objects.create(
            owner=self.user,
            title="City Break",
            destination="Oslo",
            country="",
            start_date=today + timedelta(days=5),
            end_date=today + timedelta(days=8),
            travelers=1,
            currency="USD",
        )
        prompt = _build_budget_prompt(no_country_trip)
        self.assertIn("- Destination: Oslo\n", prompt)
        self.assertNotIn("Oslo,", prompt)

        prompt_with_country = _build_budget_prompt(self.trip)
        self.assertIn("- Destination: Tokyo, Japan\n", prompt_with_country)

        self.client.force_login(self.user)
        list_resp = self.client.get(
            reverse("budget:expense_list", kwargs={"trip_id": no_country_trip.id})
        )
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, "<span>Oslo</span>")
        self.assertNotContains(list_resp, "Oslo,")

        form_resp = self.client.get(
            reverse("budget:expense_create", kwargs={"trip_id": no_country_trip.id})
        )
        self.assertEqual(form_resp.status_code, 200)
        self.assertContains(form_resp, "Oslo (USD)")
        self.assertNotContains(form_resp, "Oslo,")

    def test_prompt_has_no_hardcoded_amounts_and_totals_computed_from_items(self):
        today = timezone.localdate()
        unbudgeted_trip = Trip.objects.create(
            owner=self.user,
            title="Kyoto Cultural Trip",
            destination="Kyoto",
            country="Japan",
            start_date=today + timedelta(days=10),
            end_date=today + timedelta(days=14),
            travelers=2,
            currency="USD",
        )
        prompt = _build_budget_prompt(unbudgeted_trip)
        for fixed_example in ("2500.00", "900.00", "500.00", "600.00", "300.00", "120.00", "80.00"):
            self.assertNotIn(fixed_example, prompt)
        self.assertIn("<positive_number>", prompt)

        # Even if AI omits or miscalculates totals, _normalize_ai_proposal computes exact sums
        raw_ai = {
            "recommended_total_budget": 99999,
            "summary": "Computed from itemized AI estimates.",
            "categories": [
                {"category": "food", "estimated_amount": 1, "rationale": "Ramen & street markets"},
            ],
            "proposed_expenses": [
                {"title": "Ryokan Stay", "category": "accommodation", "amount": "725.50", "notes": "3 nights"},
                {"title": "Nishiki Market & Meals", "category": "food", "amount": 210.25, "notes": "All days"},
                {"title": "Tea Ceremony", "category": "activities", "amount": "64.25", "notes": "2 guests"},
            ],
        }
        normalized = _normalize_ai_proposal(raw_ai, "USD")
        self.assertEqual(normalized["recommended_total_budget"], "1000.00")
        self.assertEqual(normalized["proposed_items_total"], "1000.00")
        cat_map = {c["category"]: c for c in normalized["categories"]}
        self.assertEqual(cat_map["accommodation"]["estimated_amount"], "725.50")
        self.assertEqual(cat_map["food"]["estimated_amount"], "210.25")
        self.assertEqual(cat_map["activities"]["estimated_amount"], "64.25")
        self.assertEqual(cat_map["food"]["rationale"], "Ramen & street markets")

    def test_ai_proposal_persisted_in_db_and_applied_by_id(self):
        # Manual expense should never be wiped when applying AI proposal
        manual_exp = Expense.objects.create(
            trip=self.trip,
            title="Visa Fee",
            category=Expense.Category.OTHER,
            amount=Decimal("45.00"),
            is_ai_generated=False,
        )

        ai_payload = {
            "summary": "Persisted Tokyo proposal.",
            "categories": [
                {"category": "accommodation", "rationale": "Central hotel"},
                {"category": "activities", "estimated_amount": 200, "rationale": "Shrines & museums"},
            ],
            "proposed_expenses": [
                {
                    "title": "Shibuya Hotel",
                    "category": "accommodation",
                    "amount": 850,
                    "notes": "5 nights",
                },
                {
                    "title": "Metro & Shinkansen",
                    "category": "transport",
                    "amount": 150,
                    "notes": "Rail passes",
                },
            ],
        }
        ok_resp = MagicMock(status_code=200)
        ok_resp.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": json.dumps(ai_payload)}]}}]
        }

        propose_url = reverse("budget:api_ai_propose", kwargs={"trip_id": self.trip.id})
        apply_url = reverse("budget:api_ai_apply", kwargs={"trip_id": self.trip.id})

        with patch.dict(os.environ, {"GEMINI_API_KEY": "test_key", "GEMINI_API_KEYS": ""}):
            with patch("budget.services.requests.post", return_value=ok_resp):
                propose_resp = self.api.post(propose_url, {}, format="json")

        self.assertEqual(propose_resp.status_code, 201)
        proposal_id = propose_resp.data["id"]
        self.assertTrue(AIBudgetProposal.objects.filter(pk=proposal_id, is_applied=False).exists())

        # Reloading the HTML budget page renders the unapplied proposal from PostgreSQL
        self.client.force_login(self.user)
        page_resp = self.client.get(
            reverse("budget:expense_list", kwargs={"trip_id": self.trip.id})
        )
        self.assertContains(page_resp, 'id="saved-ai-proposal-data"')
        self.assertContains(page_resp, "Shibuya Hotel")

        # Apply using only proposal_id (no browser-held amounts/expenses payload required)
        apply_resp = self.api.post(
            apply_url,
            {
                "proposal_id": proposal_id,
                "apply_budget": True,
                "apply_expenses": True,
                "replace_existing_ai": True,
            },
            format="json",
        )
        self.assertEqual(apply_resp.status_code, 200)
        self.assertEqual(apply_resp.data["applied_expenses_count"], 2)

        self.trip.refresh_from_db()
        self.assertEqual(self.trip.budget, Decimal("1200.00"))
        self.assertTrue(Expense.objects.filter(pk=manual_exp.pk).exists())
        self.assertEqual(self.trip.expenses.filter(is_ai_generated=True).count(), 2)
        self.assertTrue(AIBudgetProposal.objects.get(pk=proposal_id).is_applied)

        # Once applied, reloading HTML page no longer shows a pending unapplied proposal banner
        after_resp = self.client.get(
            reverse("budget:expense_list", kwargs={"trip_id": self.trip.id})
        )
        self.assertNotContains(after_resp, 'id="saved-ai-proposal-data"')

    def test_all_trips_budget_overview_page_and_filters(self):
        today = timezone.localdate()
        bdt_trip = Trip.objects.create(
            owner=self.user,
            title="Cox's Bazar Weekend",
            destination="Cox's Bazar",
            country="Bangladesh",
            start_date=today + timedelta(days=15),
            end_date=today + timedelta(days=18),
            travelers=2,
            budget=Decimal("24400.00"),
            currency="BDT",
        )
        archived_trip = Trip.objects.create(
            owner=self.user,
            title="Old Sylhet Trip",
            destination="Sylhet",
            country="Bangladesh",
            start_date=today - timedelta(days=40),
            end_date=today - timedelta(days=37),
            travelers=1,
            budget=Decimal("5000.00"),
            currency="BDT",
            is_archived=True,
        )
        Trip.objects.create(
            owner=self.other_user,
            title="Private Stranger Trip",
            destination="Rome",
            country="Italy",
            start_date=today + timedelta(days=5),
            end_date=today + timedelta(days=9),
            travelers=1,
            budget=Decimal("900.00"),
            currency="USD",
        )
        AIBudgetProposal.objects.create(
            trip=self.trip,
            currency="USD",
            recommended_total_budget=Decimal("2200.00"),
            proposed_items_total=Decimal("2200.00"),
            summary="Pending proposal",
            categories=[],
            proposed_expenses=[],
            is_applied=False,
        )

        self.client.force_login(self.user)
        with patch("destinations.services.currency.usd_to", return_value=122.0):
            resp = self.client.get(reverse("budget:index"))
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "Manage Trips &amp; Budgets")
            self.assertNotContains(resp, "+ New Trip")
            self.assertContains(resp, "Tokyo Autumn Adventure")
            self.assertContains(resp, "Cox&#x27;s Bazar Weekend")
            self.assertContains(resp, "AI Proposal Saved")
            # 3000 USD + (24400 BDT / 122 = 200 USD) = 3200.00 USD
            self.assertContains(resp, "USD 3200.00")
            self.assertNotContains(resp, "Old Sylhet Trip")
            self.assertNotContains(resp, "Private Stranger Trip")

            archived_resp = self.client.get(reverse("budget:index") + "?status=archived")
            self.assertEqual(archived_resp.status_code, 200)
            self.assertContains(archived_resp, archived_trip.title)
            self.assertNotContains(archived_resp, bdt_trip.title)

    def test_strict_expense_date_within_trip_dates_and_validation_guards(self):
        self.client.force_login(self.user)
        add_url = reverse("budget:expense_create", kwargs={"trip_id": self.trip.id})

        # 1. HTML date input carries min/max attributes matching trip start/end dates
        get_resp = self.client.get(add_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, f'min="{self.trip.start_date}"')
        self.assertContains(get_resp, f'max="{self.trip.end_date}"')

        # 2. Date before trip.start_date is rejected in HTML form
        before_resp = self.client.post(
            add_url,
            {
                "title": "Early Purchase",
                "category": "other",
                "amount": "25.00",
                "date": str(self.trip.start_date - timedelta(days=1)),
                "notes": "",
            },
        )
        self.assertEqual(before_resp.status_code, 200)
        self.assertContains(before_resp, "Expense date must be within the trip dates")
        self.assertEqual(self.trip.expenses.count(), 0)

        # 3. Date after trip.end_date is rejected in HTML form
        after_resp = self.client.post(
            add_url,
            {
                "title": "Late Purchase",
                "category": "food",
                "amount": "30.00",
                "date": str(self.trip.end_date + timedelta(days=1)),
                "notes": "",
            },
        )
        self.assertEqual(after_resp.status_code, 200)
        self.assertContains(after_resp, "Expense date must be within the trip dates")
        self.assertEqual(self.trip.expenses.count(), 0)

        # 4. Valid date inside [start_date, end_date] succeeds and cannot spoof is_ai_generated via API
        api_bad_date = self.api.post(
            "/api/expenses/",
            {
                "trip": self.trip.id,
                "title": "Out of Range API",
                "category": "food",
                "amount": "40.00",
                "date": str(self.trip.end_date + timedelta(days=3)),
            },
            format="json",
        )
        self.assertEqual(api_bad_date.status_code, 400)
        self.assertIn("date", api_bad_date.data)

        api_ok = self.api.post(
            "/api/expenses/",
            {
                "trip": self.trip.id,
                "title": "  Valid Lunch  ",
                "category": "food",
                "amount": "40.00",
                "date": str(self.trip.end_date),
                "is_ai_generated": True,
            },
            format="json",
        )
        self.assertEqual(api_ok.status_code, 201)
        created_exp = Expense.objects.get(pk=api_ok.data["id"])
        self.assertEqual(created_exp.title, "Valid Lunch")
        self.assertFalse(created_exp.is_ai_generated)

        # 5. String "false" for apply_expenses in ai-apply does not accidentally create expenses
        prop = AIBudgetProposal.objects.create(
            trip=self.trip,
            currency="USD",
            recommended_total_budget=Decimal("1800.00"),
            proposed_items_total=Decimal("1800.00"),
            summary="String bool test",
            categories=[],
            proposed_expenses=[
                {"title": "AI Hotel", "category": "accommodation", "amount": "1800.00", "notes": ""}
            ],
        )
        apply_resp = self.api.post(
            reverse("budget:api_ai_apply", kwargs={"trip_id": self.trip.id}),
            {
                "proposal_id": prop.id,
                "apply_budget": "true",
                "apply_expenses": "false",
            },
            format="json",
        )
        self.assertEqual(apply_resp.status_code, 200)
        self.assertEqual(apply_resp.data["applied_expenses_count"], 0)
        self.assertEqual(self.trip.expenses.filter(is_ai_generated=True).count(), 0)

    def test_gemini_model_fallback_on_timeout_and_free_tier_403_guidance(self):
        ai_payload = {
            "summary": "Fallback model succeeded.",
            "categories": [{"category": "food", "rationale": "Local meals"}],
            "proposed_expenses": [
                {
                    "title": "Ramen & Izakaya",
                    "category": "food",
                    "amount": 320,
                    "notes": "All days",
                }
            ],
        }
        ok_resp = MagicMock(status_code=200)
        ok_resp.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": json.dumps(ai_payload)}]}}]
        }

        # 1. Quoted keys are stripped cleanly, and if primary model times out, fallback model succeeds
        with patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": '"quoted_free_key"',
                "GEMINI_API_KEYS": "",
                "GEMINI_MODEL": "gemini-3.8-flash",
                "GEMINI_FALLBACK_MODEL": "gemini-3-flash-preview",
            },
        ):
            with patch(
                "budget.services.requests.post",
                side_effect=[
                    __import__("requests").Timeout("Read timed out"),
                    ok_resp,
                ],
            ) as mock_post:
                proposal = propose_trip_budget_with_ai(self.trip)
                self.assertEqual(mock_post.call_count, 2)
                first_call_url = mock_post.call_args_list[0].args[0]
                second_call_url = mock_post.call_args_list[1].args[0]
                self.assertIn("gemini-3.8-flash", first_call_url)
                self.assertIn("gemini-3-flash-preview", second_call_url)
                sent_header_key = mock_post.call_args_list[1].kwargs["headers"]["x-goog-api-key"]
                self.assertEqual(sent_header_key, "quoted_free_key")
                self.assertEqual(proposal["recommended_total_budget"], "320.00")

        # 2. Project-level HTTP 403 "free tier is not available" stops fast with clear AI Studio instructions
        disabled_403 = MagicMock(status_code=403)
        disabled_403.json.return_value = {
            "error": {
                "message": "The Gemini API free tier is not available for this project. To use the Gemini API, please set up billing."
            }
        }
        from .services import AIBudgetError

        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "bad_project_key", "GEMINI_API_KEYS": ""},
        ):
            with patch("budget.services.requests.post", return_value=disabled_403) as mock_403:
                with self.assertRaises(AIBudgetError) as ctx:
                    propose_trip_budget_with_ai(self.trip)
                # Fails immediately after checking the key on the primary model instead of 4x retries
                self.assertEqual(mock_403.call_count, 1)
                self.assertIn("Create API key in new project", str(ctx.exception))

    def test_postgresql_check_constraints_bulk_insert_and_cascade_cleanup(self):
        from django.db import IntegrityError, connection, transaction

        # 1. PostgreSQL enforces CheckConstraint on Expense.amount > 0 even on direct ORM save()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Expense.objects.create(
                    trip=self.trip,
                    title="Zero Expense",
                    category=Expense.Category.OTHER,
                    amount=Decimal("0.00"),
                    date=self.trip.start_date,
                )

        # 2. PostgreSQL enforces CheckConstraints on AIBudgetProposal totals > 0
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AIBudgetProposal.objects.create(
                    trip=self.trip,
                    currency="USD",
                    recommended_total_budget=Decimal("0.00"),
                    proposed_items_total=Decimal("100.00"),
                )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AIBudgetProposal.objects.create(
                    trip=self.trip,
                    currency="USD",
                    recommended_total_budget=Decimal("100.00"),
                    proposed_items_total=Decimal("-5.00"),
                )

        # 3. Verify all 4 composite PostgreSQL indexes exist in pg_indexes
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT indexname
                FROM pg_indexes
                WHERE tablename IN ('budget_expense', 'budget_aibudgetproposal')
                """
            )
            pg_index_names = {row[0] for row in cursor.fetchall()}
        for expected_idx in (
            "expense_trip_date_idx",
            "expense_trip_category_idx",
            "expense_trip_ai_flag_idx",
            "ai_prop_trip_applied_idx",
        ):
            self.assertIn(expected_idx, pg_index_names)

        # 4. apply_ai_proposal inserts all 6 items in a single PostgreSQL bulk INSERT (6 queries incl. SAVEPOINT + RELEASE)
        prop = AIBudgetProposal.objects.create(
            trip=self.trip,
            currency="USD",
            recommended_total_budget=Decimal("900.00"),
            proposed_items_total=Decimal("900.00"),
            summary="Batch insert test",
            categories=[],
            proposed_expenses=[
                {"title": f"Item {i}", "category": "food", "amount": "150.00", "notes": ""}
                for i in range(6)
            ],
        )
        with self.assertNumQueries(6):
            # 1: SAVEPOINT, 2: UPDATE trips_trip, 3: DELETE old AI expenses,
            # 4: single UNNEST bulk INSERT for all 6 items, 5: UPDATE proposal, 6: RELEASE SAVEPOINT
            created = apply_ai_proposal(
                self.trip,
                proposal=prop,
                apply_budget=True,
                apply_expenses=True,
                replace_existing_ai=True,
            )
        self.assertEqual(len(created), 6)
        self.assertEqual(self.trip.expenses.count(), 6)

        # 5. ON DELETE CASCADE removes both Expense and AIBudgetProposal rows in PostgreSQL
        trip_id = self.trip.id
        self.trip.delete()
        self.assertEqual(Expense.objects.filter(trip_id=trip_id).count(), 0)
        self.assertEqual(AIBudgetProposal.objects.filter(trip_id=trip_id).count(), 0)

    def test_seed_budget_demo_command_is_idempotent_and_date_valid(self):
        from io import StringIO

        from django.core.management import call_command
        from django.core.management.base import CommandError

        seed_user = User.objects.create_user(
            username="cloud_demo_user",
            email="cloud_demo@example.com",
            password="password123",
        )

        # 1. First run creates 3 multi-currency trips (BDT, USD, EUR), 12 expenses, and 2 AI proposals
        out1 = StringIO()
        call_command("seed_budget_demo", username="cloud_demo@example.com", stdout=out1)
        self.assertIn("3 trip(s) created", out1.getvalue())

        seeded_trips = Trip.objects.filter(owner=seed_user)
        self.assertEqual(seeded_trips.count(), 3)
        self.assertEqual(
            set(seeded_trips.values_list("currency", flat=True)),
            {"BDT", "USD", "EUR"},
        )
        self.assertEqual(
            set(t.status for t in seeded_trips),
            {"ongoing", "upcoming", "completed"},
        )
        seeded_expenses = Expense.objects.filter(trip__owner=seed_user).select_related("trip")
        self.assertEqual(seeded_expenses.count(), 12)
        for exp in seeded_expenses:
            exp.full_clean()
            self.assertGreaterEqual(exp.date, exp.trip.start_date)
            self.assertLessEqual(exp.date, exp.trip.end_date)

        self.assertEqual(
            AIBudgetProposal.objects.filter(trip__owner=seed_user).count(), 2
        )
        from itinerary.ai.services import get_recommended_activities_budget

        kyoto_trip = Trip.objects.get(owner=seed_user, title="Kyoto Spring Heritage Tour")
        self.assertEqual(get_recommended_activities_budget(kyoto_trip), Decimal("260.00"))
        self.assertEqual(kyoto_trip.ai_budget_proposals.first().proposed_expenses, [])

        # 2. Running a second time is 100% idempotent (0 duplicates created)
        out2 = StringIO()
        call_command("seed_budget_demo", username="cloud_demo_user", stdout=out2)
        self.assertIn("0 trip(s) created (3 existing reused)", out2.getvalue())
        self.assertIn("0 expense(s) inserted", out2.getvalue())
        self.assertEqual(Trip.objects.filter(owner=seed_user).count(), 3)
        self.assertEqual(Expense.objects.filter(trip__owner=seed_user).count(), 12)
        self.assertEqual(
            AIBudgetProposal.objects.filter(trip__owner=seed_user).count(), 2
        )
        from itinerary.ai.services import get_recommended_activities_budget

        kyoto_trip = Trip.objects.get(owner=seed_user, title="Kyoto Spring Heritage Tour")
        self.assertEqual(get_recommended_activities_budget(kyoto_trip), Decimal("260.00"))
        self.assertEqual(kyoto_trip.ai_budget_proposals.first().proposed_expenses, [])

        # 3. --reset cleanly rebuilds expenses & proposals on the existing trips
        Expense.objects.filter(trip__owner=seed_user).first().delete()
        self.assertEqual(Expense.objects.filter(trip__owner=seed_user).count(), 11)
        call_command("seed_budget_demo", username="cloud_demo_user", reset=True, stdout=StringIO())
        self.assertEqual(Expense.objects.filter(trip__owner=seed_user).count(), 12)

        # 4. Unknown username raises a clear CommandError
        with self.assertRaises(CommandError):
            call_command("seed_budget_demo", username="nonexistent_person_xyz")

    def test_transaction_atomic_rollback_preserves_db_state_on_failure(self):
        from django.db import DatabaseError

        original_budget = self.trip.budget
        manual_exp = Expense.objects.create(
            trip=self.trip,
            title="Manual Flight",
            category=Expense.Category.TRANSPORT,
            amount=Decimal("500.00"),
            date=self.trip.start_date,
            is_ai_generated=False,
        )
        old_ai_exp = Expense.objects.create(
            trip=self.trip,
            title="Previous AI Hotel",
            category=Expense.Category.ACCOMMODATION,
            amount=Decimal("700.00"),
            date=self.trip.start_date,
            is_ai_generated=True,
        )
        prop = AIBudgetProposal.objects.create(
            trip=self.trip,
            currency="USD",
            recommended_total_budget=Decimal("1950.00"),
            proposed_items_total=Decimal("1950.00"),
            summary="Rollback verification proposal",
            categories=[],
            proposed_expenses=[
                {"title": "New AI Stay", "category": "accommodation", "amount": "1950.00", "notes": ""}
            ],
            is_applied=False,
        )

        # Simulate a database failure right at bulk_create AFTER Trip.budget update & old AI delete
        with patch.object(
            Expense.objects,
            "bulk_create",
            side_effect=DatabaseError("Simulated mid-transaction DB failure"),
        ):
            with self.assertRaises(DatabaseError):
                apply_ai_proposal(
                    self.trip,
                    proposal=prop,
                    apply_budget=True,
                    apply_expenses=True,
                    replace_existing_ai=True,
                )

        # Entire transaction rolled back: budget unchanged, previous AI expense NOT lost, proposal still unapplied
        self.trip.refresh_from_db()
        prop.refresh_from_db()
        self.assertEqual(self.trip.budget, original_budget)
        self.assertFalse(prop.is_applied)
        self.assertIsNone(prop.applied_at)
        self.assertTrue(Expense.objects.filter(pk=manual_exp.pk).exists())
        self.assertTrue(Expense.objects.filter(pk=old_ai_exp.pk).exists())
        self.assertFalse(Expense.objects.filter(title="New AI Stay").exists())

    def test_postgresql_decimal_precision_jsonb_roundtrip_and_admin_query_bound(self):
        # 1. Exact Decimal(12,2) arithmetic in PostgreSQL ORM Sum() without float drift
        cents_amounts = [
            Decimal("19.99"),
            Decimal("0.01"),
            Decimal("333.33"),
            Decimal("666.67"),
            Decimal("1234.56"),
        ]
        Expense.objects.bulk_create(
            [
                Expense(
                    trip=self.trip,
                    title=f"Precision Row {idx}",
                    category=Expense.Category.FOOD,
                    amount=amt,
                    date=self.trip.start_date,
                )
                for idx, amt in enumerate(cents_amounts)
            ]
        )
        summary = get_trip_budget_summary(self.trip)
        self.assertEqual(summary["total_spent"], Decimal("2254.56"))
        self.assertEqual(summary["remaining_budget"], Decimal("745.44"))

        # 2. PostgreSQL JSONB round-trip fidelity (Unicode symbols + nested structures)
        categories_json = [
            {"category": "food", "label": "Food", "estimated_amount": "500.50", "rationale": "Sushi & Matcha 🍵 — ৳/€/$"}
        ]
        items_json = [
            {"title": "Tsukiji Breakfast 🍣", "category": "food", "amount": "500.50", "notes": "2 pax × 5 days"}
        ]
        prop = AIBudgetProposal.objects.create(
            trip=self.trip,
            currency="USD",
            recommended_total_budget=Decimal("500.50"),
            proposed_items_total=Decimal("500.50"),
            summary="Unicode JSONB check",
            categories=categories_json,
            proposed_expenses=items_json,
        )
        prop_from_db = AIBudgetProposal.objects.get(pk=prop.pk)
        self.assertEqual(prop_from_db.categories, categories_json)
        self.assertEqual(prop_from_db.proposed_expenses, items_json)

        # 3. Admin changelist uses list_select_related("trip") so 15 expenses do NOT trigger 15 extra Trip queries
        admin_user = User.objects.create_superuser(
            username="db_admin_tester",
            email="admin_test@example.com",
            password="password123",
        )
        today = timezone.localdate()
        extra_trips = [
            Trip.objects.create(
                owner=self.user,
                title=f"Admin Join Trip {i}",
                destination="Seoul",
                country="South Korea",
                start_date=today + timedelta(days=i + 1),
                end_date=today + timedelta(days=i + 4),
                travelers=1,
                budget=Decimal("500.00"),
                currency="USD",
            )
            for i in range(10)
        ]
        Expense.objects.bulk_create(
            [
                Expense(
                    trip=t,
                    title=f"Seoul Meal {idx}",
                    category=Expense.Category.FOOD,
                    amount=Decimal("25.00"),
                    date=t.start_date,
                )
                for idx, t in enumerate(extra_trips)
            ]
        )
        self.client.force_login(admin_user)
        with self.assertNumQueries(5):
            # 1: session, 2: user, 3-4: counts, 5: single INNER JOIN budget_expense + trips_trip for all 15 rows
            admin_resp = self.client.get(reverse("admin:budget_expense_changelist"))
        self.assertEqual(admin_resp.status_code, 200)
        self.assertContains(admin_resp, "Admin Join Trip 0")
        self.assertContains(admin_resp, "Admin Join Trip 9")

        # 4. User DELETE CASCADE removes User -> Trips -> Expenses + AIBudgetProposals in PostgreSQL
        owner_id = self.user.id
        self.user.delete()
        self.assertEqual(Trip.objects.filter(owner_id=owner_id).count(), 0)
        self.assertEqual(Expense.objects.count(), 0)
        self.assertEqual(AIBudgetProposal.objects.count(), 0)

    def test_category_only_budget_ai_integrates_with_itinerary_and_autosyncs_expenses(self):
        from itinerary.ai.services import get_recommended_activities_budget
        from itinerary.models import AIPlan, ItineraryItem

        from .services import sync_itinerary_to_budget_expenses

        # 1. Prompt explicitly forbids generating an itinerary and requests 6-category estimates only
        prompt = _build_budget_prompt(self.trip)
        self.assertNotIn("proposed_expenses", prompt)
        self.assertIn("do NOT generate a day-by-day itinerary", prompt)

        # 2. Pure 6-category AI response (no proposed_expenses) normalizes & persists cleanly
        cat_only_payload = {
            "summary": "6-category recommended budget for Tokyo.",
            "categories": [
                {"category": "accommodation", "estimated_amount": 1100, "rationale": "5 nights hotel"},
                {"category": "food", "estimated_amount": 500, "rationale": "Daily meals"},
                {"category": "transport", "estimated_amount": 250, "rationale": "Metro & airport train"},
                {"category": "activities", "estimated_amount": 400, "rationale": "Museums & shrines"},
                {"category": "shopping", "estimated_amount": 150, "rationale": "Souvenirs"},
                {"category": "other", "estimated_amount": 100, "rationale": "SIM & buffer"},
            ],
        }
        ok_resp = MagicMock(status_code=200)
        ok_resp.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": json.dumps(cat_only_payload)}]}}]
        }
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test_key", "GEMINI_API_KEYS": ""}):
            with patch("budget.services.requests.post", return_value=ok_resp):
                proposal = propose_trip_budget_with_ai(self.trip)

        self.assertEqual(proposal["recommended_total_budget"], "2500.00")
        self.assertEqual(proposal["proposed_expenses"], [])

        # Member 3's get_recommended_activities_budget reads our saved proposal seamlessly!
        act_budget = get_recommended_activities_budget(self.trip)
        self.assertEqual(act_budget, Decimal("400.00"))

        # 3. Manual expense added by user (e.g. Accommodation) must stay untouched during itinerary auto-sync
        manual_hotel = Expense.objects.create(
            trip=self.trip,
            title="Shinjuku Hotel Booking",
            category=Expense.Category.ACCOMMODATION,
            amount=Decimal("1050.00"),
            date=self.trip.start_date,
            is_ai_generated=False,
        )

        # 4. Simulate Member 3's generated AIPlan with priced & free (0.00) items across types
        plan = AIPlan.objects.create(trip=self.trip, status=AIPlan.Status.GENERATED)
        food_item = ItineraryItem.objects.create(
            ai_plan=plan,
            day_number=1,
            time_block="Morning",
            title="Tsukiji Sushi Breakfast",
            description="Fresh sushi set",
            activity_type="food",
            location="Tsukiji Outer Market",
            estimated_cost=Decimal("45.00"),
            order=0,
        )
        sight_item = ItineraryItem.objects.create(
            ai_plan=plan,
            day_number=2,
            time_block="Afternoon",
            title="TeamLab Planets Ticket",
            description="Digital art museum",
            activity_type="sightseeing",
            location="Toyosu",
            estimated_cost=Decimal("38.00"),
            order=1,
        )
        trans_item = ItineraryItem.objects.create(
            ai_plan=plan,
            day_number=3,
            time_block="Evening",
            title="Narita Express Return",
            description="Airport train",
            activity_type="transport",
            location="Tokyo Station",
            estimated_cost=Decimal("32.00"),
            order=2,
        )
        free_rest_item = ItineraryItem.objects.create(
            ai_plan=plan,
            day_number=2,
            time_block="Evening",
            title="Hotel Lounge Rest",
            description="Free evening relaxation",
            activity_type="rest",
            location="Shinjuku",
            estimated_cost=Decimal("0.00"),
            order=3,
        )

        # Opening the trip's HTML Budget page auto-syncs priced itinerary items category-wise!
        self.client.force_login(self.user)
        page_resp = self.client.get(
            reverse("budget:expense_list", kwargs={"trip_id": self.trip.id})
        )
        self.assertEqual(page_resp.status_code, 200)
        self.assertContains(page_resp, "Recommend Budget with AI")
        self.assertContains(page_resp, "Apply Recommended Budget")
        self.assertContains(page_resp, 'id="ai-categories-section" class="hidden"')
        self.assertContains(page_resp, 'id="ai-items-section" class="hidden"')
        self.assertContains(page_resp, 'id="itinerary-sync-banner"')
        self.assertContains(page_resp, "AI Itinerary Synced:")
        self.assertContains(page_resp, "From AI Itinerary")

        # 1 manual + 3 priced itinerary items = 4 expenses (free 0.00 rest item skipped)
        self.assertEqual(self.trip.expenses.count(), 4)
        self.assertFalse(Expense.objects.filter(itinerary_item=free_rest_item).exists())
        self.assertTrue(Expense.objects.filter(pk=manual_hotel.pk).exists())

        synced_sight = Expense.objects.get(itinerary_item=sight_item)
        self.assertEqual(synced_sight.category, Expense.Category.ACTIVITIES)
        self.assertEqual(synced_sight.date, self.trip.start_date + timedelta(days=1))
        self.assertTrue(synced_sight.is_ai_generated)

        synced_food = Expense.objects.get(itinerary_item=food_item)
        self.assertEqual(synced_food.category, Expense.Category.FOOD)

        synced_trans = Expense.objects.get(itinerary_item=trans_item)
        self.assertEqual(synced_trans.category, Expense.Category.TRANSPORT)

        # 5. If Member 3 edits an activity's cost/title in Itinerary Planner, auto-sync updates in-place (no duplicates!)
        sight_item.title = "TeamLab Planets VIP Entry"
        sight_item.estimated_cost = Decimal("55.00")
        sight_item.save()

        sync_res = sync_itinerary_to_budget_expenses(self.trip)
        self.assertEqual(sync_res["created_count"], 0)
        self.assertEqual(sync_res["updated_count"], 1)
        self.assertEqual(self.trip.expenses.count(), 4)
        synced_sight.refresh_from_db()
        self.assertEqual(synced_sight.title, "TeamLab Planets VIP Entry")
        self.assertEqual(synced_sight.amount, Decimal("55.00"))

        # 6. If Member 3 regenerates a brand-new AIPlan, old plan's synced expenses are replaced cleanly
        new_plan = AIPlan.objects.create(trip=self.trip, status=AIPlan.Status.GENERATED)
        new_act = ItineraryItem.objects.create(
            ai_plan=new_plan,
            day_number=1,
            time_block="Morning",
            title="Meiji Shrine Guided Walk",
            description="Cultural tour",
            activity_type="activity",
            location="Harajuku",
            estimated_cost=Decimal("25.00"),
            order=0,
        )
        regen_sync = sync_itinerary_to_budget_expenses(self.trip)
        self.assertEqual(regen_sync["removed_count"], 3)
        self.assertEqual(regen_sync["created_count"], 1)
        # Manual hotel expense + 1 new itinerary expense = 2 total
        self.assertEqual(self.trip.expenses.count(), 2)
        self.assertTrue(Expense.objects.filter(pk=manual_hotel.pk).exists())
        self.assertTrue(Expense.objects.filter(itinerary_item=new_act).exists())











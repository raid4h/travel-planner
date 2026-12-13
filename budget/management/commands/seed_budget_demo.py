from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from budget.models import AIBudgetProposal, Expense
from trips.models import Trip


class Command(BaseCommand):
    help = (
        "Idempotently seeds multi-currency trips, expenses, and AI budget proposals "
        "into PostgreSQL for Budget & Dashboard testing without primary-key collisions."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--username",
            type=str,
            default="",
            help="Username (or email) of an existing user to attach demo trips and budgets to.",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Rebuild the seeded demo trips' expenses and AI proposals cleanly.",
        )

    def _resolve_user(self, raw_identifier):
        User = get_user_model()
        if raw_identifier:
            ident = raw_identifier.strip()
            user = (
                User.objects.filter(username=ident).first()
                or User.objects.filter(email__iexact=ident).first()
            )
            if not user:
                raise CommandError(
                    f"No user found matching '{ident}'. Create the account first or pass a valid --username."
                )
            return user

        user = User.objects.order_by("id").first()
        if not user:
            raise CommandError(
                "No users exist in the database yet. Register an account or run createsuperuser first."
            )
        return user

    def _build_seed_blueprints(self, today):
        return [
            {
                "title": "Sylhet Tea Gardens Escape",
                "destination": "Sylhet",
                "country": "Bangladesh",
                "start_date": today - timedelta(days=2),
                "end_date": today + timedelta(days=3),
                "travelers": 2,
                "travel_style": Trip.TravelStyle.BUDGET,
                "interests": ["Nature", "Food", "Culture"],
                "budget": Decimal("18500.00"),
                "currency": "BDT",
                "notes": "Ongoing domestic trip showcasing BDT expenses and live USD/BDT Dashboard conversion.",
                "expenses": [
                    {
                        "title": "Intercity Train Tickets (Dhaka-Sylhet)",
                        "category": Expense.Category.TRANSPORT,
                        "amount": Decimal("1640.00"),
                        "day_offset": 0,
                        "notes": "2 round-trip Shovon Chair seats",
                        "is_ai_generated": False,
                    },
                    {
                        "title": "Sreemangal Eco Resort Stay",
                        "category": Expense.Category.ACCOMMODATION,
                        "amount": Decimal("7500.00"),
                        "day_offset": 0,
                        "notes": "3 nights twin room",
                        "is_ai_generated": False,
                    },
                    {
                        "title": "Panshi Restaurant & Seven-Layer Tea",
                        "category": Expense.Category.FOOD,
                        "amount": Decimal("2150.00"),
                        "day_offset": 1,
                        "notes": "Local Sylheti platter & tea tasting",
                        "is_ai_generated": False,
                    },
                    {
                        "title": "Ratargul Swamp Forest Boat Tour",
                        "category": Expense.Category.ACTIVITIES,
                        "amount": Decimal("1800.00"),
                        "day_offset": 2,
                        "notes": "Guided country boat hire + entry",
                        "is_ai_generated": False,
                    },
                    {
                        "title": "Manipuri Handloom & Tea Leaf Souvenirs",
                        "category": Expense.Category.SHOPPING,
                        "amount": Decimal("1450.00"),
                        "day_offset": 2,
                        "notes": "Fresh tea packets & crafts",
                        "is_ai_generated": False,
                    },
                ],
                "ai_proposal": None,
            },
            {
                "title": "Kyoto Spring Heritage Tour",
                "destination": "Kyoto",
                "country": "Japan",
                "start_date": today + timedelta(days=14),
                "end_date": today + timedelta(days=19),
                "travelers": 2,
                "travel_style": Trip.TravelStyle.BALANCED,
                "interests": ["Culture", "History", "Food"],
                "budget": Decimal("2400.00"),
                "currency": "USD",
                "notes": "Upcoming international trip with a saved pending Gemini AI pricing proposal.",
                "expenses": [
                    {
                        "title": "JR Kansai Area Rail Pass",
                        "category": Expense.Category.TRANSPORT,
                        "amount": Decimal("190.00"),
                        "day_offset": 0,
                        "notes": "Pre-booked regional rail passes for 2 travelers",
                        "is_ai_generated": False,
                    },
                    {
                        "title": "Gion Boutique Hotel Deposit",
                        "category": Expense.Category.ACCOMMODATION,
                        "amount": Decimal("450.00"),
                        "day_offset": 0,
                        "notes": "Advance reservation deposit",
                        "is_ai_generated": False,
                    },
                ],
                "ai_proposal": {
                    "is_applied": False,
                    "summary": (
                        "Balanced 6-day Kyoto estimate for 2 travelers covering central machiya lodging, "
                        "IC transit cards, Nishiki Market dining, and temple entry passes."
                    ),
                    "categories": [
                        {
                            "category": "accommodation",
                            "label": "Accommodation",
                            "estimated_amount": "1100.00",
                            "rationale": "5 nights mid-range hotel near Kawaramachi (~$220/night).",
                        },
                        {
                            "category": "food",
                            "label": "Food",
                            "estimated_amount": "540.00",
                            "rationale": "Ramen, izakaya dinners, and Nishiki street food (~$45/person/day).",
                        },
                        {
                            "category": "transport",
                            "label": "Transport",
                            "estimated_amount": "280.00",
                            "rationale": "Haruka Airport Express, ICOCA subway cards, and Arashiyama tram.",
                        },
                        {
                            "category": "activities",
                            "label": "Activities",
                            "estimated_amount": "260.00",
                            "rationale": "Kiyomizu-dera, Kinkaku-ji, tea ceremony, and bamboo grove tours.",
                        },
                        {
                            "category": "shopping",
                            "label": "Shopping",
                            "estimated_amount": "150.00",
                            "rationale": "Uji matcha, ceramics, and temple goshuin keepsakes.",
                        },
                    ],
                    "proposed_expenses": [
                        {
                            "title": "Kawaramachi Mid-Range Hotel (5 Nights)",
                            "category": "accommodation",
                            "category_label": "Accommodation",
                            "amount": "1100.00",
                            "notes": "5 nights x $220 double room",
                        },
                        {
                            "title": "Nishiki Market, Ramen & Izakaya Dining",
                            "category": "food",
                            "category_label": "Food",
                            "amount": "540.00",
                            "notes": "6 days x 2 travelers",
                        },
                        {
                            "title": "Airport Express & Kyoto Subway Passes",
                            "category": "transport",
                            "category_label": "Transport",
                            "amount": "280.00",
                            "notes": "Kansai transfer + daily transit",
                        },
                        {
                            "title": "Temples, Tea Ceremony & Cultural Tickets",
                            "category": "activities",
                            "category_label": "Activities",
                            "amount": "260.00",
                            "notes": "2 travelers guided tea ceremony + shrine entries",
                        },
                        {
                            "title": "Uji Matcha & Craft Souvenirs",
                            "category": "shopping",
                            "category_label": "Shopping",
                            "amount": "150.00",
                            "notes": "Local artisanal gifts",
                        },
                    ],
                },
            },
            {
                "title": "Alpine Munich Weekend",
                "destination": "Munich",
                "country": "Germany",
                "start_date": today - timedelta(days=25),
                "end_date": today - timedelta(days=22),
                "travelers": 1,
                "travel_style": Trip.TravelStyle.BALANCED,
                "interests": ["History", "Food", "Culture"],
                "budget": Decimal("920.00"),
                "currency": "EUR",
                "notes": "Completed EUR trip showcasing multi-currency normalization and archive history.",
                "expenses": [
                    {
                        "title": "Altstadt Guesthouse (3 Nights)",
                        "category": Expense.Category.ACCOMMODATION,
                        "amount": Decimal("420.00"),
                        "day_offset": 0,
                        "notes": "3 nights x EUR 140 near Marienplatz",
                        "is_ai_generated": True,
                    },
                    {
                        "title": "Bayern Ticket & S-Bahn Airport Transfer",
                        "category": Expense.Category.TRANSPORT,
                        "amount": Decimal("95.00"),
                        "day_offset": 0,
                        "notes": "Regional rail + metro day passes",
                        "is_ai_generated": True,
                    },
                    {
                        "title": "Viktualienmarkt & Bavarian Beer Hall Meals",
                        "category": Expense.Category.FOOD,
                        "amount": Decimal("185.00"),
                        "day_offset": 1,
                        "notes": "4 days meals and bakery breakfasts",
                        "is_ai_generated": False,
                    },
                    {
                        "title": "Residenz Museum & Neuschwanstein Day Tour",
                        "category": Expense.Category.ACTIVITIES,
                        "amount": Decimal("130.00"),
                        "day_offset": 2,
                        "notes": "Castle entry + audio guide",
                        "is_ai_generated": False,
                    },
                    {
                        "title": "Travel Adapter & Locker Fees",
                        "category": Expense.Category.OTHER,
                        "amount": Decimal("28.00"),
                        "day_offset": 3,
                        "notes": "Station luggage storage & adapter",
                        "is_ai_generated": False,
                    },
                ],
                "ai_proposal": {
                    "is_applied": True,
                    "summary": "Applied 4-day solo Munich budget in EUR.",
                    "categories": [
                        {
                            "category": "accommodation",
                            "label": "Accommodation",
                            "estimated_amount": "420.00",
                            "rationale": "Central guesthouse for 3 nights.",
                        },
                        {
                            "category": "transport",
                            "label": "Transport",
                            "estimated_amount": "95.00",
                            "rationale": "Airport S-Bahn + regional rail pass.",
                        },
                    ],
                    "proposed_expenses": [
                        {
                            "title": "Altstadt Guesthouse (3 Nights)",
                            "category": "accommodation",
                            "category_label": "Accommodation",
                            "amount": "420.00",
                            "notes": "3 nights x EUR 140 near Marienplatz",
                        },
                        {
                            "title": "Bayern Ticket & S-Bahn Airport Transfer",
                            "category": "transport",
                            "category_label": "Transport",
                            "amount": "95.00",
                            "notes": "Regional rail + metro day passes",
                        },
                    ],
                },
            },
        ]

    @transaction.atomic
    def handle(self, *args, **options):
        user = self._resolve_user(options["username"])
        reset = bool(options["reset"])
        today = timezone.localdate()
        blueprints = self._build_seed_blueprints(today)

        trips_created = 0
        trips_reused = 0
        expenses_created = 0
        proposals_created = 0

        for bp in blueprints:
            trip, created = Trip.objects.get_or_create(
                owner=user,
                title=bp["title"],
                defaults={
                    "destination": bp["destination"],
                    "country": bp["country"],
                    "start_date": bp["start_date"],
                    "end_date": bp["end_date"],
                    "travelers": bp["travelers"],
                    "travel_style": bp["travel_style"],
                    "interests": bp["interests"],
                    "budget": bp["budget"],
                    "currency": bp["currency"],
                    "notes": bp["notes"],
                },
            )
            if created:
                trips_created += 1
            else:
                trips_reused += 1
                if reset:
                    trip.destination = bp["destination"]
                    trip.country = bp["country"]
                    trip.start_date = bp["start_date"]
                    trip.end_date = bp["end_date"]
                    trip.travelers = bp["travelers"]
                    trip.travel_style = bp["travel_style"]
                    trip.interests = bp["interests"]
                    trip.budget = bp["budget"]
                    trip.currency = bp["currency"]
                    trip.notes = bp["notes"]
                    trip.save()
                    trip.expenses.all().delete()
                    trip.ai_budget_proposals.all().delete()

            # Build strictly date-bounded expenses without duplicating existing titles
            existing_titles = set(trip.expenses.values_list("title", flat=True))
            new_expense_objs = []
            for exp_data in bp["expenses"]:
                if exp_data["title"] in existing_titles:
                    continue
                target_date = min(
                    max(
                        trip.start_date + timedelta(days=exp_data["day_offset"]),
                        trip.start_date,
                    ),
                    trip.end_date,
                )
                new_expense_objs.append(
                    Expense(
                        trip=trip,
                        title=exp_data["title"],
                        category=exp_data["category"],
                        amount=exp_data["amount"],
                        date=target_date,
                        notes=exp_data["notes"],
                        is_ai_generated=exp_data["is_ai_generated"],
                    )
                )

            if new_expense_objs:
                Expense.objects.bulk_create(new_expense_objs)
                expenses_created += len(new_expense_objs)

            prop_data = bp["ai_proposal"]
            if prop_data and not trip.ai_budget_proposals.exists():
                items_total = sum(
                    (Decimal(item["amount"]) for item in prop_data["proposed_expenses"]),
                    Decimal("0.00"),
                )
                is_applied = prop_data["is_applied"]
                AIBudgetProposal.objects.create(
                    trip=trip,
                    currency=trip.currency,
                    recommended_total_budget=items_total,
                    proposed_items_total=items_total,
                    summary=prop_data["summary"],
                    categories=prop_data["categories"],
                    proposed_expenses=prop_data["proposed_expenses"],
                    is_applied=is_applied,
                    applied_at=timezone.now() if is_applied else None,
                )
                proposals_created += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded Budget & Dashboard demo data for user '{user.username}': "
                f"{trips_created} trip(s) created ({trips_reused} existing reused), "
                f"{expenses_created} expense(s) inserted, "
                f"{proposals_created} AI budget proposal(s) saved."
            )
        )

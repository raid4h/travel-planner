from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Expense(models.Model):
    """An individual expense belonging to a Trip."""

    class Category(models.TextChoices):
        FOOD = "food", "Food"
        TRANSPORT = "transport", "Transport"
        ACCOMMODATION = "accommodation", "Accommodation"
        ACTIVITIES = "activities", "Activities"
        SHOPPING = "shopping", "Shopping"
        OTHER = "other", "Other"

    trip = models.ForeignKey(
        "trips.Trip",
        on_delete=models.CASCADE,
        related_name="expenses",
    )
    itinerary_item = models.OneToOneField(
        "itinerary.ItineraryItem",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="synced_expense",
    )
    title = models.CharField(max_length=150)
    category = models.CharField(
        max_length=20,
        choices=Category.choices,
        default=Category.OTHER,
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    date = models.DateField(default=timezone.localdate)
    notes = models.TextField(blank=True)
    is_ai_generated = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="expense_amount_greater_than_zero",
            ),
        ]
        indexes = [
            models.Index(
                fields=["trip", "-date", "-created_at"],
                name="expense_trip_date_idx",
            ),
            models.Index(
                fields=["trip", "category"],
                name="expense_trip_category_idx",
            ),
            models.Index(
                fields=["trip", "is_ai_generated"],
                name="expense_trip_ai_flag_idx",
            ),
        ]

    def __str__(self):
        return f"{self.title} - {self.amount} ({self.get_category_display()})"

    def clean(self):
        errors = {}
        if self.amount is not None and self.amount <= 0:
            errors["amount"] = "Expense amount must be greater than zero."
        if self.title is not None:
            self.title = self.title.strip()
            if not self.title:
                errors["title"] = "Expense title cannot be blank."
        if self.trip_id and self.date is not None:
            if self.date < self.trip.start_date or self.date > self.trip.end_date:
                errors["date"] = (
                    f"Expense date must be within the trip dates "
                    f"({self.trip.start_date} to {self.trip.end_date})."
                )
        if errors:
            raise ValidationError(errors)


class AIBudgetProposal(models.Model):
    """Persists Gemini AI budget and itemized pricing proposals in PostgreSQL."""

    trip = models.ForeignKey(
        "trips.Trip",
        on_delete=models.CASCADE,
        related_name="ai_budget_proposals",
    )
    currency = models.CharField(max_length=10, default="USD")
    recommended_total_budget = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    proposed_items_total = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    summary = models.TextField(blank=True)
    categories = models.JSONField(default=list)
    proposed_expenses = models.JSONField(default=list)
    is_applied = models.BooleanField(default=False)
    applied_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(recommended_total_budget__gt=0),
                name="ai_proposal_recommended_budget_gt_zero",
            ),
            models.CheckConstraint(
                condition=Q(proposed_items_total__gt=0),
                name="ai_proposal_items_total_gt_zero",
            ),
        ]
        indexes = [
            models.Index(
                fields=["trip", "is_applied", "-created_at"],
                name="ai_prop_trip_applied_idx",
            ),
        ]

    def __str__(self):
        status_label = "Applied" if self.is_applied else "Pending"
        return (
            f"AI Proposal ({self.currency} {self.recommended_total_budget}, "
            f"{status_label}) - {self.trip.title}"
        )



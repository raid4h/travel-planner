from django.contrib import admin

from .models import AIBudgetProposal, Expense


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_select_related = ("trip", "itinerary_item")
    list_display = (
        "title",
        "trip",
        "category",
        "amount",
        "date",
        "is_ai_generated",
        "itinerary_item",
        "created_at",
    )
    list_filter = ("category", "is_ai_generated", "date")
    search_fields = ("title", "notes", "trip__title", "trip__destination")
    ordering = ("-date", "-created_at")


@admin.register(AIBudgetProposal)
class AIBudgetProposalAdmin(admin.ModelAdmin):
    list_select_related = ("trip",)
    list_display = (
        "trip",
        "recommended_total_budget",
        "currency",
        "is_applied",
        "applied_at",
        "created_at",
    )
    list_filter = ("is_applied", "currency", "created_at")
    search_fields = ("trip__title", "trip__destination", "summary")
    ordering = ("-created_at", "-id")



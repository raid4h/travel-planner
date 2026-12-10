from django.urls import path
from . import api_views, views, pdf_views

app_name = "itinerary"

urlpatterns = [
    # Frontend planner page
    path(
        "itinerary/planner/",
        views.planner_page,
        name="planner"
    ),

    # AI Itinerary APIs
    path(
        "api/itineraries/",
        api_views.AIPlanListCreateView.as_view(),
        name="ai-plan-list"
    ),

    path(
        "api/itineraries/<int:pk>/",
        api_views.AIPlanDetailView.as_view(),
        name="ai-plan-detail"
    ),

    path(
        "api/itineraries/generate/",
        api_views.GenerateItineraryView.as_view(),
        name="generate-itinerary"
    ),

    # Update Itinerary Activity API
    path(
        "api/itinerary-items/<int:pk>/",
        api_views.UpdateItineraryItemView.as_view(),
        name="update-itinerary-item"
    ),

    # Reorder Itinerary Activities API
    path(
        "api/itinerary-items/reorder/",
        api_views.ReorderItineraryItemsView.as_view(),
        name="reorder-itinerary-items"
    ),

    # Download Itinerary PDF API
    path(
        "api/itineraries/<int:pk>/pdf/",
        pdf_views.DownloadItineraryPDFView.as_view(),
        name="download-itinerary-pdf"
    ),
]

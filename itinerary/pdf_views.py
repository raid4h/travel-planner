from io import BytesIO

from django.http import HttpResponse
from django.shortcuts import get_object_or_404

from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import PermissionDenied

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
)

from .models import AIPlan


class DownloadItineraryPDFView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        ai_plan = get_object_or_404(
            AIPlan.objects.select_related("trip").prefetch_related("items"),
            pk=pk,
        )

        if ai_plan.trip.owner_id != request.user.id:
            raise PermissionDenied(
                "You do not have permission to download this itinerary."
            )

        trip = ai_plan.trip

        buffer = BytesIO()

        document = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=18 * mm,
            leftMargin=18 * mm,
            topMargin=18 * mm,
            bottomMargin=18 * mm,
        )

        styles = getSampleStyleSheet()

        title_style = ParagraphStyle(
            "CustomTitle",
            parent=styles["Title"],
            fontSize=22,
            leading=28,
            textColor=colors.HexColor("#1D4ED8"),
            spaceAfter=12,
        )

        heading_style = ParagraphStyle(
            "DayHeading",
            parent=styles["Heading2"],
            fontSize=15,
            textColor=colors.HexColor("#1D4ED8"),
            spaceBefore=14,
            spaceAfter=8,
        )

        normal_style = styles["BodyText"]

        story = []

        # Trip title
        story.append(
            Paragraph("Your Travel Itinerary", title_style)
        )

        story.append(
            Paragraph(
                f"<b>Trip:</b> {trip.title}",
                normal_style,
            )
        )

        story.append(Spacer(1, 8))

        # Destination
        destination = getattr(trip, "destination", "")

        if destination:
            story.append(
                Paragraph(
                    f"<b>Destination:</b> {destination}",
                    normal_style,
                )
            )

        # Trip duration
        duration = getattr(trip, "duration_days", "")

        if duration:
            story.append(
                Paragraph(
                    f"<b>Duration:</b> {duration} days",
                    normal_style,
                )
            )

        story.append(Spacer(1, 15))

        # Activities grouped by day
        items = list(
            ai_plan.items.all().order_by(
                "day_number",
                "order",
            )
        )

        grouped_days = {}

        for item in items:
            grouped_days.setdefault(
                item.day_number,
                [],
            ).append(item)

        total_cost = sum(
            (item.estimated_cost for item in items),
            start=0,
        )

        for day_number, activities in grouped_days.items():

            story.append(
                Paragraph(
                    f"Day {day_number}",
                    heading_style,
                )
            )

            table_data = [
                [
                    "Time",
                    "Activity",
                    "Location",
                    "Estimated Cost",
                ]
            ]

            for activity in activities:

                table_data.append([
                    Paragraph(
                        str(activity.time_block),
                        normal_style,
                    ),
                    Paragraph(
                        f"<b>{activity.title}</b><br/>"
                        f"{activity.description}",
                        normal_style,
                    ),
                    Paragraph(
                        activity.location or "-",
                        normal_style,
                    ),
                    str(activity.estimated_cost),
                ])

            activity_table = Table(
                table_data,
                colWidths=[
                    25 * mm,
                    75 * mm,
                    40 * mm,
                    30 * mm,
                ],
                repeatRows=1,
            )

            activity_table.setStyle(
                TableStyle([
                    (
                        "BACKGROUND",
                        (0, 0),
                        (-1, 0),
                        colors.HexColor("#1D4ED8"),
                    ),
                    (
                        "TEXTCOLOR",
                        (0, 0),
                        (-1, 0),
                        colors.white,
                    ),
                    (
                        "FONTNAME",
                        (0, 0),
                        (-1, 0),
                        "Helvetica-Bold",
                    ),
                    (
                        "GRID",
                        (0, 0),
                        (-1, -1),
                        0.5,
                        colors.HexColor("#D1D5DB"),
                    ),
                    (
                        "VALIGN",
                        (0, 0),
                        (-1, -1),
                        "TOP",
                    ),
                    (
                        "PADDING",
                        (0, 0),
                        (-1, -1),
                        7,
                    ),
                    (
                        "BACKGROUND",
                        (0, 1),
                        (-1, -1),
                        colors.HexColor("#F9FAFB"),
                    ),
                ])
            )

            story.append(activity_table)
            story.append(Spacer(1, 12))

        # Total estimated cost
        story.append(Spacer(1, 10))

        story.append(
            Paragraph(
                f"<b>Total Estimated Cost: {total_cost}</b>",
                styles["Heading2"],
            )
        )

        document.build(story)

        pdf = buffer.getvalue()
        buffer.close()

        response = HttpResponse(
            pdf,
            content_type="application/pdf",
        )

        response["Content-Disposition"] = (
            f'attachment; filename="itinerary_{ai_plan.id}.pdf"'
        )

        return response
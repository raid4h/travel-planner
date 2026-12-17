from decimal import Decimal
from io import BytesIO

from django.http import HttpResponse
from django.shortcuts import get_object_or_404

from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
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

from budget.models import AIBudgetProposal
from itinerary.models import AIPlan


class DownloadItineraryPDFView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        ai_plan = get_object_or_404(
            AIPlan.objects.prefetch_related("items"),
            pk=pk,
            trip__owner=request.user,
        )

        trip = ai_plan.trip
        currency = (trip.currency or "BDT").upper()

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
            "ItineraryTitle",
            parent=styles["Title"],
            fontSize=21,
            leading=26,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#1e3a8a"),
            spaceAfter=8,
        )

        subtitle_style = ParagraphStyle(
            "ItinerarySubtitle",
            parent=styles["Normal"],
            fontSize=10,
            leading=15,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#64748b"),
            spaceAfter=18,
        )

        section_style = ParagraphStyle(
            "SectionHeading",
            parent=styles["Heading2"],
            fontSize=14,
            leading=18,
            textColor=colors.HexColor("#1d4ed8"),
            spaceBefore=14,
            spaceAfter=8,
        )

        normal_style = ParagraphStyle(
            "ItineraryNormal",
            parent=styles["Normal"],
            fontSize=9,
            leading=13,
        )

        small_style = ParagraphStyle(
            "SmallText",
            parent=styles["Normal"],
            fontSize=8,
            leading=11,
            textColor=colors.HexColor("#475569"),
        )

        def money(value):
            amount = Decimal(str(value or "0"))
            return f"{currency} {amount:,.2f}"

        story = []

        # =================================
        # TITLE AND TRIP INFORMATION
        # =================================

        story.append(
            Paragraph("TRAVEL ITINERARY", title_style)
        )

        story.append(
            Paragraph(
                f"{trip.destination}, {trip.country}",
                subtitle_style,
            )
        )

        trip_data = [
            ["Trip Duration", f"{trip.duration_days} Days"],
            ["Travelers", str(trip.travelers)],
            ["Start Date", str(trip.start_date)],
            ["End Date", str(trip.end_date)],
            ["Currency", currency],
        ]

        trip_table = Table(
            trip_data,
            colWidths=[45 * mm, 115 * mm],
        )

        trip_table.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (0, -1),
                 colors.HexColor("#eff6ff")),
                ("TEXTCOLOR", (0, 0), (0, -1),
                 colors.HexColor("#1e40af")),
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("GRID", (0, 0), (-1, -1), 0.4,
                 colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ])
        )

        story.append(trip_table)
        story.append(Spacer(1, 12))

        # =================================
        # ACTIVITIES BUDGET FROM MEMBER 4
        # =================================

        proposal = (
            AIBudgetProposal.objects
            .filter(trip=trip)
            .first()
        )

        recommended_activities_budget = None

        if (
            proposal
            and (proposal.currency or "").upper() == currency
        ):
            for category in proposal.categories or []:
                if category.get("category") == "activities":
                    try:
                        recommended_activities_budget = Decimal(
                            str(category.get("estimated_amount", "0"))
                        )
                    except (ValueError, TypeError):
                        recommended_activities_budget = None

                    break

        activity_items = [
            item
            for item in ai_plan.items.all()
            if item.activity_type in ["activity", "sightseeing"]
        ]

        activities_estimated = sum(
            (
                Decimal(str(item.estimated_cost or "0"))
                for item in activity_items
            ),
            Decimal("0.00"),
        )

        story.append(
            Paragraph(
                "Recommended Activities Budget",
                section_style,
            )
        )

        if recommended_activities_budget is not None:
            remaining_budget = (
                recommended_activities_budget - activities_estimated
            )

            budget_data = [
                ["Recommended Budget",
                 money(recommended_activities_budget)],
                ["Estimated Activities Cost",
                 money(activities_estimated)],
                ["Remaining Budget",
                 money(remaining_budget)],
            ]

            budget_table = Table(
                budget_data,
                colWidths=[85 * mm, 75 * mm],
            )

            budget_table.setStyle(
                TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1),
                     colors.HexColor("#f0fdf4")),
                    ("TEXTCOLOR", (0, 0), (-1, -1),
                     colors.HexColor("#166534")),
                    ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                    ("GRID", (0, 0), (-1, -1), 0.4,
                     colors.HexColor("#bbf7d0")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 9),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ])
            )

            story.append(budget_table)

            story.append(
                Paragraph(
                    "This recommendation covers sightseeing and "
                    "activity costs only. Food, transport and other "
                    "budget categories are separate.",
                    small_style,
                )
            )

        else:
            story.append(
                Paragraph(
                    "No matching Activities budget recommendation "
                    "was found.",
                    normal_style,
                )
            )

        story.append(Spacer(1, 12))

        # =================================
        # DAILY ITINERARY
        # =================================

        story.append(
            Paragraph("Day-by-Day Activities", section_style)
        )

        all_items = list(ai_plan.items.all())

        all_items.sort(
            key=lambda item: (
                item.day_number,
                item.order,
            )
        )

        grouped_days = {}

        for item in all_items:
            grouped_days.setdefault(item.day_number, []).append(item)

        total_itinerary_cost = sum(
            (
                Decimal(str(item.estimated_cost or "0"))
                for item in all_items
            ),
            Decimal("0.00"),
        )

        for day_number in sorted(grouped_days):
            story.append(
                Paragraph(
                    f"Day {day_number}",
                    section_style,
                )
            )

            table_data = [[
                "Time",
                "Activity",
                "Type",
                "Location",
                "Estimated Cost",
            ]]

            for item in grouped_days[day_number]:
                table_data.append([
                    Paragraph(
                        str(item.time_block or "-"),
                        small_style,
                    ),
                    Paragraph(
                        str(item.title or "-"),
                        normal_style,
                    ),
                    Paragraph(
                        str(item.activity_type or "-").title(),
                        small_style,
                    ),
                    Paragraph(
                        str(item.location or "-"),
                        small_style,
                    ),
                    money(item.estimated_cost),
                ])

                table_data.append([
                    Paragraph(
                        f"<b>Details:</b> {item.description or '-'}",
                        small_style,
                    ),
                    "",
                    "",
                    "",
                    "",
                ])

            activity_table = Table(
                table_data,
                colWidths=[
                    22 * mm,
                    42 * mm,
                    24 * mm,
                    35 * mm,
                    37 * mm,
                ],
                repeatRows=1,
            )

            activity_table.setStyle(
                TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0),
                     colors.HexColor("#1e40af")),
                    ("TEXTCOLOR", (0, 0), (-1, 0),
                     colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.4,
                     colors.HexColor("#cbd5e1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ("SPAN", (0, 2), (-1, 2)),
                ])
            )

            story.append(activity_table)
            story.append(Spacer(1, 8))

        # =================================
        # TOTAL ITINERARY COST
        # =================================

        story.append(
            Paragraph(
                "Overall Estimated Itinerary Cost",
                section_style,
            )
        )

        story.append(
            Paragraph(
                f"<b>{money(total_itinerary_cost)}</b>",
                normal_style,
            )
        )

        story.append(
            Spacer(1, 20)
        )

        story.append(
            Paragraph(
                "Generated by Travel Planner",
                subtitle_style,
            )
        )

        # =================================
        # BUILD PDF RESPONSE
        # =================================

        document.build(story)

        buffer.seek(0)

        response = HttpResponse(
            buffer.getvalue(),
            content_type="application/pdf",
        )

        response["Content-Disposition"] = (
            f'attachment; filename="itinerary_{ai_plan.id}.pdf"'
        )

        return response

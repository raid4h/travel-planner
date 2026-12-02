"""Offline tests for itinerary prompts and response validation.

This file deliberately does not call the live Gemini API during test discovery.
"""
from types import SimpleNamespace

from django.test import SimpleTestCase

from itinerary.ai.prompts import build_itinerary_prompt
from itinerary.ai.validators import validate_itinerary


class ItineraryValidationTests(SimpleTestCase):
    def valid_response(self):
        return {
            "days": [{
                "day_number": 1,
                "activities": [
                    {"time_block": "Morning", "title": "Visit a museum", "description": "Explore local history.", "activity_type": "sightseeing", "location": "Museum", "estimated_cost": 100},
                    {"time_block": "Afternoon", "title": "Have lunch", "description": "Try local food.", "activity_type": "food", "location": "Restaurant", "estimated_cost": 200},
                    {"time_block": "Evening", "title": "Rest", "description": "Relax at the hotel.", "activity_type": "rest", "location": "Hotel", "estimated_cost": 0},
                ],
            }],
            "travel_tips": ["Carry water."],
        }

    def test_accepts_valid_one_day_itinerary(self):
        result = validate_itinerary(self.valid_response(), expected_days=1)
        self.assertEqual(len(result["days"]), 1)
        self.assertEqual(result["days"][0]["activities"][0]["time_block"], "Morning")

    def test_rejects_wrong_number_of_days(self):
        with self.assertRaises(ValueError):
            validate_itinerary(self.valid_response(), expected_days=2)

    def test_rejects_negative_cost(self):
        data = self.valid_response()
        data["days"][0]["activities"][0]["estimated_cost"] = -1
        with self.assertRaises(ValueError):
            validate_itinerary(data, expected_days=1)

    def test_rejects_missing_time_block(self):
        data = self.valid_response()
        data["days"][0]["activities"].pop()
        with self.assertRaises(ValueError):
            validate_itinerary(data, expected_days=1)

    def test_prompt_includes_trip_duration(self):
        trip = SimpleNamespace(
            destination="Cox's Bazar", country="Bangladesh",
            start_date="2026-12-01", end_date="2026-12-02",
            duration_days=2, travelers=2, travel_style="balanced",
            interests=["Nature"], budget="10000.00", currency="BDT", notes="",
        )
        prompt = build_itinerary_prompt(trip)
        self.assertIn("exactly 2 days", prompt)
        self.assertIn("Cox's Bazar", prompt)

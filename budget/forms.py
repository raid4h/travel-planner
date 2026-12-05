from decimal import Decimal

from django import forms

from .models import Expense

MAX_MONETARY_AMOUNT = Decimal("9999999999.99")

INPUT_CLASSES = (
    "w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm "
    "text-slate-900 shadow-sm focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-500/20"
)


class SetBudgetForm(forms.Form):
    budget = forms.DecimalField(
        min_value=Decimal("0.00"),
        max_value=MAX_MONETARY_AMOUNT,
        max_digits=12,
        decimal_places=2,
        widget=forms.NumberInput(
            attrs={
                "step": "0.01",
                "min": "0",
                "max": "9999999999.99",
                "placeholder": "e.g. 3000.00",
                "class": INPUT_CLASSES,
            }
        ),
    )


class ExpenseForm(forms.ModelForm):
    amount = forms.DecimalField(
        min_value=Decimal("0.01"),
        max_value=MAX_MONETARY_AMOUNT,
        max_digits=12,
        decimal_places=2,
        widget=forms.NumberInput(
            attrs={
                "step": "0.01",
                "min": "0.01",
                "max": "9999999999.99",
                "placeholder": "0.00",
                "class": INPUT_CLASSES,
            }
        ),
    )

    class Meta:
        model = Expense
        fields = ["title", "category", "amount", "date", "notes"]
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "placeholder": "e.g. Roundtrip Flights or Hotel Shinjuku",
                    "class": INPUT_CLASSES,
                }
            ),
            "category": forms.Select(attrs={"class": INPUT_CLASSES}),
            "date": forms.DateInput(
                attrs={
                    "type": "date",
                    "class": INPUT_CLASSES,
                }
            ),
            "notes": forms.Textarea(
                attrs={
                    "rows": 3,
                    "maxlength": "1000",
                    "placeholder": "Optional notes (e.g. 5 nights, bullet train pass...)",
                    "class": INPUT_CLASSES,
                }
            ),
        }

    def __init__(self, *args, trip=None, **kwargs):
        super().__init__(*args, **kwargs)
        if trip is None and getattr(self.instance, "trip_id", None):
            trip = self.instance.trip
        self.trip = trip

        if self.trip is not None:
            self.instance.trip = self.trip
            self.fields["date"].widget.attrs["min"] = str(self.trip.start_date)
            self.fields["date"].widget.attrs["max"] = str(self.trip.end_date)

    def clean_title(self):
        cleaned = (self.cleaned_data.get("title") or "").strip()
        if not cleaned:
            raise forms.ValidationError("Expense title cannot be blank.")
        return cleaned

    def clean_date(self):
        exp_date = self.cleaned_data.get("date")
        if exp_date is not None and self.trip is not None:
            if exp_date < self.trip.start_date or exp_date > self.trip.end_date:
                raise forms.ValidationError(
                    f"Expense date must be within the trip dates "
                    f"({self.trip.start_date} to {self.trip.end_date})."
                )
        return exp_date

    def clean_notes(self):
        notes = (self.cleaned_data.get("notes") or "").strip()
        if len(notes) > 1000:
            raise forms.ValidationError("Notes must be 1000 characters or fewer.")
        return notes


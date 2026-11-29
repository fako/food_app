from django import forms

from common.dates import today
from weights.models import WeightLog


class WeightLogForm(forms.ModelForm):
    class Meta:
        model = WeightLog
        fields = ["day", "weight"]
        labels = {"day": "Day", "weight": "Weight"}

    def clean_day(self):
        day = self.cleaned_data["day"]
        if day > today():
            raise forms.ValidationError("You can't log a weight for a day in the future.")
        return day

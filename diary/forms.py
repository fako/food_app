from django import forms

from diary.models import NutritionGoal


class NutritionGoalForm(forms.ModelForm):
    class Meta:
        model = NutritionGoal
        fields = ["calories", "carbs", "fat", "protein"]
        labels = {
            "calories": "Calories",
            "carbs": "Carbs",
            "fat": "Fat",
            "protein": "Protein",
        }


class GramsForm(forms.Form):
    grams = forms.IntegerField(min_value=1, max_value=10000)

from django import forms

from foods.models import FoodItem
from foods.nutrition import NutritionEstimate


NUTRIENT_FIELDS = (
    ("calories", "Calories", "kcal"),
    ("carbs", "Carbs", "g"),
    ("fat", "Fat", "g"),
    ("protein", "Protein", "g"),
)


def per_100g_field(label: str) -> forms.FloatField:
    return forms.FloatField(label=label, min_value=0, max_value=1000, required=True)


class FoodItemForm(forms.ModelForm):
    """
    Edits a food item with nutritional values per 100 gram, while the model stores them per gram.
    """
    calories_per_100g = per_100g_field("Calories")
    carbs_per_100g = per_100g_field("Carbs")
    fat_per_100g = per_100g_field("Fat")
    protein_per_100g = per_100g_field("Protein")
    # Set when the values in the form were just filled in by a nutrition estimator
    estimated = forms.BooleanField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = FoodItem
        fields = ["title"]

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.fields["title"].widget.attrs.update(autocomplete="off")
        if self.instance.pk and not self.is_bound:
            for name, _, _ in NUTRIENT_FIELDS:
                self.initial[f"{name}_per_100g"] = round(getattr(self.instance, name) * 100, 1)

    @property
    def nutrient_fields(self) -> list[tuple[forms.BoundField, str]]:
        return [(self[f"{name}_per_100g"], unit) for name, _, unit in NUTRIENT_FIELDS]

    def apply_estimate(self, estimate: NutritionEstimate) -> "FoodItemForm":
        """
        A copy of this (bound) form with the estimated values filled in, for the user to check before saving.
        """
        data = self.data.copy()
        for name, _, _ in NUTRIENT_FIELDS:
            data[self.add_prefix(f"{name}_per_100g")] = str(round(getattr(estimate, name), 1))
        data[self.add_prefix("estimated")] = "True"
        return self.__class__(data, instance=self.instance, prefix=self.prefix)

    def save(self, commit: bool = True) -> FoodItem:
        food_item = super().save(commit=False)
        changed_values = False
        for name, _, _ in NUTRIENT_FIELDS:
            per_100g = self.cleaned_data[f"{name}_per_100g"]
            # The form shows one decimal, so only a difference at that precision is a change
            if food_item.pk is None or round(getattr(food_item, name) * 100, 1) != round(per_100g, 1):
                changed_values = True
                setattr(food_item, name, per_100g / 100)
        if self.cleaned_data.get("estimated"):
            food_item.is_estimated = True
        elif changed_values:
            # A person typed the values, so they are no longer just an estimate
            food_item.is_estimated = False
        if commit:
            food_item.save()
        return food_item

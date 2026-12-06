from django import forms

from foods.models import DEFAULT_QUANTITY, FoodItem


NUTRIENT_FIELDS = (
    ("calories", "Calories", "kcal"),
    ("carbs", "Carbs", "g"),
    ("fat", "Fat", "g"),
    ("protein", "Protein", "g"),
)


def per_100g_field(label: str) -> forms.FloatField:
    return forms.FloatField(label=label, min_value=0, max_value=1000, required=False)


class FoodItemForm(forms.ModelForm):
    """
    Edits a food item with nutritional values per 100 gram, while the model stores them per gram.
    Values are optional. With verify=True the values are required, and saving marks the food as verified.
    The default quantity is not a nutritional value: it is never needed to verify and changing it keeps a verification.
    A new food belongs to owner.
    """
    default_quantity = forms.FloatField(label="Default quantity", min_value=0.1, max_value=10000, required=False)
    calories_per_100g = per_100g_field("Calories")
    carbs_per_100g = per_100g_field("Carbs")
    fat_per_100g = per_100g_field("Fat")
    protein_per_100g = per_100g_field("Protein")

    class Meta:
        model = FoodItem
        fields = ["title", "default_quantity"]

    def __init__(self, *args, verify: bool = False, owner=None, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.verify = verify
        if owner is not None and self.instance.pk is None:
            self.instance.owner = owner
        self.fields["title"].widget.attrs.update(autocomplete="off")
        if not self.is_bound:
            # Shows "100" instead of "100.0"
            self.initial["default_quantity"] = f"{self.instance.default_quantity:g}"
        if self.instance.pk and not self.is_bound:
            for name, _, _ in NUTRIENT_FIELDS:
                value = getattr(self.instance, name)
                self.initial[f"{name}_per_100g"] = None if value is None else round(value * 100, 1)

    @property
    def nutrient_fields(self) -> list[tuple[forms.BoundField, str]]:
        return [(self[f"{name}_per_100g"], unit) for name, _, unit in NUTRIENT_FIELDS]

    @property
    def can_verify(self) -> bool:
        """
        Whether every nutrient field has a value, which is what verifying needs.
        """
        return all(bound_field.value() not in (None, "") for bound_field, _ in self.nutrient_fields)

    def clean(self) -> dict:
        cleaned_data = super().clean()
        if self.verify:
            for name, _, _ in NUTRIENT_FIELDS:
                field_name = f"{name}_per_100g"
                if cleaned_data.get(field_name) is None and field_name not in self.errors:
                    self.add_error(field_name, "Needed to verify")
        return cleaned_data

    def save(self, commit: bool = True, user=None) -> FoodItem:
        food_item = super().save(commit=False)
        if food_item.default_quantity is None:
            # An empty field means the usual quantity
            food_item.default_quantity = DEFAULT_QUANTITY
        changed_values = False
        for name, _, _ in NUTRIENT_FIELDS:
            per_100g = self.cleaned_data[f"{name}_per_100g"]
            current = getattr(food_item, name)
            # The form shows one decimal, so only a difference at that precision is a change
            current_100g = None if current is None else round(current * 100, 1)
            new_100g = None if per_100g is None else round(per_100g, 1)
            if food_item.pk is None or current_100g != new_100g:
                changed_values = True
                setattr(food_item, name, None if per_100g is None else per_100g / 100)
        if self.verify:
            food_item.verify(user)
        elif changed_values:
            # Values that were checked are no longer checked once they change
            food_item.unverify()
        if changed_values:
            # A person changed the values, so whatever the background fill found before no longer applies
            food_item.estimation_attempted_at = None
        if commit:
            food_item.save()
        return food_item


def food_item_form(request, instance: FoodItem | None = None, initial: dict | None = None) -> FoodItemForm:
    """
    The food form for a request. Submitting with the button named "action" and value "verify" verifies the food.
    A new food belongs to the user of the request.
    """
    data = request.POST if request.method == "POST" else None
    verify = data is not None and data.get("action") == "verify"
    return FoodItemForm(data, instance=instance, initial=initial, verify=verify, owner=request.user)

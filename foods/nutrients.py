from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Nutrients:
    """
    An amount of energy and macronutrients: calories in kcal, the rest in grams.
    """
    calories: float = 0.0
    carbs: float = 0.0
    fat: float = 0.0
    protein: float = 0.0

    def __add__(self, other: "Nutrients") -> "Nutrients":
        return Nutrients(
            calories=self.calories + other.calories,
            carbs=self.carbs + other.carbs,
            fat=self.fat + other.fat,
            protein=self.protein + other.protein,
        )

    def scale(self, factor: float) -> "Nutrients":
        return Nutrients(
            calories=self.calories * factor,
            carbs=self.carbs * factor,
            fat=self.fat * factor,
            protein=self.protein * factor,
        )

    @classmethod
    def total(cls, items: Iterable["Nutrients"]) -> "Nutrients":
        result = cls()
        for item in items:
            result = result + item
        return result

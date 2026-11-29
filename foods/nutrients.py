from collections.abc import Iterable
from dataclasses import dataclass


def _add(first: float | None, second: float | None) -> float | None:
    if first is None and second is None:
        return None
    return (first or 0.0) + (second or 0.0)


def _scale(value: float | None, factor: float) -> float | None:
    return None if value is None else value * factor


@dataclass(frozen=True)
class Nutrients:
    """
    An amount of energy and macronutrients: calories in kcal, the rest in grams.
    A value is None when it is unknown, for instance for a food that nobody filled in yet.
    Totals count unknown values as zero.
    """
    calories: float | None = 0.0
    carbs: float | None = 0.0
    fat: float | None = 0.0
    protein: float | None = 0.0

    def __add__(self, other: "Nutrients") -> "Nutrients":
        return Nutrients(
            calories=_add(self.calories, other.calories),
            carbs=_add(self.carbs, other.carbs),
            fat=_add(self.fat, other.fat),
            protein=_add(self.protein, other.protein),
        )

    def scale(self, factor: float) -> "Nutrients":
        return Nutrients(
            calories=_scale(self.calories, factor),
            carbs=_scale(self.carbs, factor),
            fat=_scale(self.fat, factor),
            protein=_scale(self.protein, factor),
        )

    @property
    def is_complete(self) -> bool:
        return None not in (self.calories, self.carbs, self.fat, self.protein)

    @property
    def is_empty(self) -> bool:
        return all(value is None for value in (self.calories, self.carbs, self.fat, self.protein))

    @classmethod
    def total(cls, items: Iterable["Nutrients"]) -> "Nutrients":
        result = cls()  # starts at zero, so a total is always a number
        for item in items:
            result = result + item
        return result

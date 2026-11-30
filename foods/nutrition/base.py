from abc import ABC, abstractmethod

from pydantic import BaseModel, Field

from foods.nutrients import Nutrients


class NutritionEstimate(BaseModel):
    """
    Estimated nutritional values per 100 gram of a food. Doubles as the JSON schema LLMs answer in.
    """
    calories: float = Field(ge=0, description="Energy in kcal per 100 gram")
    carbs: float = Field(ge=0, description="Carbohydrates in gram per 100 gram")
    fat: float = Field(ge=0, description="Fat in gram per 100 gram")
    protein: float = Field(ge=0, description="Protein in gram per 100 gram")

    @property
    def per_100g(self) -> Nutrients:
        return Nutrients(calories=self.calories, carbs=self.carbs, fat=self.fat, protein=self.protein)


class NutritionEstimateError(Exception):
    """
    The estimator could not come up with an estimate. The message is shown to the user.
    """


class NutritionEstimator(ABC):
    """
    Strategy for filling in nutritional values of a food that only has a title.
    Register implementations in foods.nutrition.ESTIMATORS and select one with the NUTRITION_ESTIMATOR setting.
    """

    name: str = ""
    label: str = ""

    def is_available(self) -> bool:
        return True

    @abstractmethod
    def estimate(self, title: str, known: Nutrients | None = None) -> NutritionEstimate:
        """
        Returns the estimated values per 100 gram for the food with the given title, or raises
        NutritionEstimateError. Known values (per 100 gram) may guide the estimate, estimators are free to ignore them.
        """


class NoNutritionEstimator(NutritionEstimator):
    """
    Used when no estimator is configured. The interface hides estimation when this is the active strategy.
    """

    name = "none"
    label = "Nobody"

    def is_available(self) -> bool:
        return False

    def estimate(self, title: str, known: Nutrients | None = None) -> NutritionEstimate:
        raise NutritionEstimateError("No nutrition estimator is configured.")

from django.conf import settings

from foods.nutrition.base import (NoNutritionEstimator, NutritionEstimate, NutritionEstimateError,
                                  NutritionEstimator)
from foods.nutrition.anthropic import AnthropicNutritionEstimator
from foods.nutrition.openai import OpenAINutritionEstimator


ESTIMATORS: dict[str, type[NutritionEstimator]] = {
    NoNutritionEstimator.name: NoNutritionEstimator,
    OpenAINutritionEstimator.name: OpenAINutritionEstimator,
    AnthropicNutritionEstimator.name: AnthropicNutritionEstimator,
}


def get_nutrition_estimator() -> NutritionEstimator:
    """
    The estimator selected by the NUTRITION_ESTIMATOR setting, or one that estimates nothing when that one is
    unknown or can't work in this installation.
    """
    estimator_class = ESTIMATORS.get(settings.NUTRITION_ESTIMATOR, NoNutritionEstimator)
    estimator = estimator_class()
    if not estimator.is_available():
        return NoNutritionEstimator()
    return estimator


__all__ = [
    "AnthropicNutritionEstimator",
    "ESTIMATORS",
    "NoNutritionEstimator",
    "NutritionEstimate",
    "NutritionEstimateError",
    "NutritionEstimator",
    "OpenAINutritionEstimator",
    "get_nutrition_estimator",
]

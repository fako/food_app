"""
Fills in missing nutritional values of foods in the background, with an LLM estimate.

A food whose values get filled in this way is no longer verified: a person checks the estimate and corrects it.
The Celery task in foods.tasks runs this every few minutes.
"""
import logging
from dataclasses import dataclass, field

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q, QuerySet
from django.utils import timezone

from foods.models import FoodItem
from foods.nutrients import Nutrients
from foods.nutrition import AnthropicNutritionEstimator, NutritionEstimateError, NutritionEstimator


logger = logging.getLogger(__name__)


NUTRIENTS = ("calories", "carbs", "fat", "protein")
MISSING_NUTRIENTS = Q(calories__isnull=True) | Q(carbs__isnull=True) | Q(fat__isnull=True) | Q(protein__isnull=True)
# Only zeros means nobody filled the food in yet, unless a person verified those zeros (water, salt)
PLACEHOLDER_NUTRIENTS = Q(verified_at__isnull=True) & ~Q(calories__gt=0) & ~Q(carbs__gt=0) & ~Q(fat__gt=0) & \
    ~Q(protein__gt=0)


@dataclass
class FillReport:
    filled: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        return f"filled {len(self.filled)}, failed {len(self.failed)}"


def due_for_estimation() -> Q:
    """
    Foods never asked about, or asked about long enough ago to try again.
    """
    retry_before = timezone.now() - settings.NUTRITION_FILL_RETRY_AFTER
    return Q(estimation_attempted_at__isnull=True) | Q(estimation_attempted_at__lt=retry_before)


def foods_to_fill() -> QuerySet[FoodItem]:
    """
    Foods missing at least one value that are due for an estimate, the ones never asked about first.
    """
    return (
        FoodItem.objects.filter(MISSING_NUTRIENTS | PLACEHOLDER_NUTRIENTS).filter(due_for_estimation())
        .order_by(F("estimation_attempted_at").asc(nulls_first=True), "created_at")
    )


def claim(food_item: FoodItem) -> bool:
    """
    Marks the food as attempted. False when another run claimed it first, so two runs never ask about one food.
    """
    claimed = FoodItem.objects.filter(pk=food_item.pk).filter(due_for_estimation())\
        .update(estimation_attempted_at=timezone.now())
    return claimed == 1


def missing_nutrients(food_item: FoodItem) -> list[str]:
    """
    The values the background fill may fill in: the unknown ones, or all of them when the food only has zeros.
    """
    values = [getattr(food_item, name) for name in NUTRIENTS]
    if not food_item.is_verified and not any(value for value in values):
        return list(NUTRIENTS)
    return [name for name, value in zip(NUTRIENTS, values) if value is None]


def fill_food_item(food_item: FoodItem, estimator: NutritionEstimator) -> list[str]:
    """
    Asks the estimator about the food and stores the values that are missing. Values a person entered stay.
    Returns the names of the values it filled in.
    """
    missing = missing_nutrients(food_item)
    if not missing:
        return []
    # Values that will be replaced say nothing about the food, so the estimator doesn't get to see them
    per_100g = food_item.per_100g
    known = Nutrients(**{name: None if name in missing else getattr(per_100g, name) for name in NUTRIENTS})
    estimate = estimator.estimate(food_item.title, known=known)
    with transaction.atomic():
        # Read again under lock: a person may have edited or deleted the food while the estimator was thinking
        food_item = FoodItem.objects.select_for_update().filter(pk=food_item.pk).first()
        if food_item is None:
            return []
        filled = []
        for name in missing_nutrients(food_item):
            setattr(food_item, name, round(getattr(estimate, name), 1) / 100)
            filled.append(name)
        if filled:
            food_item.unverify()
            food_item.save(update_fields=[*filled, "verified_at", "verified_by", "updated_at"])
    return filled


def fill_missing_nutrition(limit: int | None = None, estimator: NutritionEstimator | None = None) -> FillReport:
    """
    Fills in missing values for at most limit foods (NUTRITION_FILL_BATCH_SIZE by default).
    """
    estimator = estimator or AnthropicNutritionEstimator()
    report = FillReport()
    if not estimator.is_available():
        logger.info("Skipping nutrition fill: the %s estimator is not configured", estimator.label)
        return report
    limit = settings.NUTRITION_FILL_BATCH_SIZE if limit is None else limit
    for food_item in foods_to_fill()[:limit]:
        if not claim(food_item):
            continue
        try:
            filled = fill_food_item(food_item, estimator)
        except NutritionEstimateError as error:
            logger.warning("Could not fill nutrition of %s: %s", food_item.title, error)
            report.failed.append(food_item.title)
            continue
        if filled:
            logger.info("Filled %s of %s", ", ".join(filled), food_item.title)
            report.filled.append(food_item.title)
    return report

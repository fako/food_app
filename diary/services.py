from dataclasses import dataclass, field
from datetime import date

from django.db import transaction

from diary.models import FoodLog, MealRecipe, NutritionGoal, Section
from foods.models import FoodItem
from foods.nutrients import Nutrients
from recipes.models import Recipe


@dataclass(frozen=True)
class Budget:
    label: str
    used: float
    goal: float

    @property
    def left(self) -> float:
        return self.goal - self.used

    @property
    def is_over(self) -> bool:
        # Rounded, so that 2000.4 of 2000 kcal does not read as "0 kcal over"
        return round(self.used) > round(self.goal)

    @property
    def percent(self) -> float:
        if self.goal <= 0:
            return 100.0 if self.used > 0 else 0.0
        return round(min(100.0, self.used / self.goal * 100), 1)


def budgets_for(nutrients: Nutrients, goal: NutritionGoal) -> tuple[Budget, list[Budget]]:
    calories = Budget("Calories", nutrients.calories, goal.calories)
    macros = [
        Budget("Carbs", nutrients.carbs, goal.carbs),
        Budget("Fat", nutrients.fat, goal.fat),
        Budget("Protein", nutrients.protein, goal.protein),
    ]
    return calories, macros


@dataclass
class DiarySection:
    day: date
    section: Section
    logs: list[FoodLog] = field(default_factory=list)
    meal_recipe: MealRecipe | None = None

    @property
    def key(self) -> str:
        return self.section.value

    @property
    def label(self) -> str:
        return self.section.label

    @property
    def nutrients(self) -> Nutrients:
        return Nutrients.total(log.nutrients for log in self.logs)


@dataclass
class DiaryDay:
    day: date
    sections: list[DiarySection]
    goal: NutritionGoal

    @property
    def nutrients(self) -> Nutrients:
        return Nutrients.total(section.nutrients for section in self.sections)

    @property
    def calories_budget(self) -> Budget:
        return budgets_for(self.nutrients, self.goal)[0]

    @property
    def macro_budgets(self) -> list[Budget]:
        return budgets_for(self.nutrients, self.goal)[1]


def get_diary_day(user, day: date) -> DiaryDay:
    sections = {section: DiarySection(day=day, section=section) for section in Section}
    logs = FoodLog.objects.filter(user=user, day=day).select_related("food_item")
    for log in logs:
        sections[Section(log.section)].logs.append(log)
    for meal_recipe in MealRecipe.objects.filter(user=user, day=day).select_related("recipe"):
        sections[Section(meal_recipe.section)].meal_recipe = meal_recipe
    return DiaryDay(day=day, sections=list(sections.values()), goal=NutritionGoal.for_user(user))


def get_diary_section(user, day: date, section: Section) -> DiarySection:
    return DiarySection(
        day=day,
        section=section,
        logs=list(FoodLog.objects.filter(user=user, day=day, section=section).select_related("food_item")),
        meal_recipe=MealRecipe.objects.filter(user=user, day=day, section=section).select_related("recipe").first(),
    )


def recent_food_items(user, limit: int = 15) -> list[FoodItem]:
    """
    The food items of this user that they logged most recently, most recent first. Logs can point at foods of
    others (before foods had owners, they were shared), those are left out.
    """
    recent_ids: list[int] = []
    for food_item_id in FoodLog.objects.filter(user=user).order_by("-created_at").values_list("food_item_id",
                                                                                              flat=True)[:200]:
        if food_item_id not in recent_ids:
            recent_ids.append(food_item_id)
        if len(recent_ids) >= limit:
            break
    food_items = FoodItem.objects.owned_by(user).in_bulk(recent_ids)
    return [food_items[food_item_id] for food_item_id in recent_ids if food_item_id in food_items]


def add_food(user, day: date, section: Section, food_item: FoodItem, grams: int | None = None) -> FoodLog:
    """
    Logs a food. Without grams the log gets the food's default quantity.
    """
    if grams is None:
        grams = food_item.default_grams
    return FoodLog.objects.create(user=user, day=day, section=section, food_item=food_item, grams=grams)


@transaction.atomic
def copy_section(user, day: date, section: Section, to_day: date, to_section: Section | None = None) -> int:
    """
    Copies the logs of a meal to a meal on another day (by default the same meal, but yesterday's dinner may be
    today's lunch). The recipe is copied along when the target meal has none yet. Returns the number of copied logs.
    """
    to_section = to_section or section
    source = get_diary_section(user, day, section)
    FoodLog.objects.bulk_create([
        FoodLog(user=user, day=to_day, section=to_section, food_item=log.food_item, grams=log.grams,
                recipe=log.recipe)
        for log in source.logs
    ])
    if source.meal_recipe and not MealRecipe.objects.filter(user=user, day=to_day, section=to_section).exists():
        MealRecipe.objects.create(user=user, day=to_day, section=to_section, recipe=source.meal_recipe.recipe)
    return len(source.logs)


@transaction.atomic
def add_recipe(user, day: date, section: Section, recipe: Recipe) -> int:
    """
    Copies the ingredients of a recipe into a meal as logs. A meal has one recipe at a time: a previous recipe is
    replaced, and the logs that were copied from it are removed. Returns the number of added logs.
    """
    previous = MealRecipe.objects.filter(user=user, day=day, section=section).first()
    if previous is not None:
        FoodLog.objects.filter(user=user, day=day, section=section, recipe=previous.recipe).delete()
        previous.delete()
    MealRecipe.objects.create(user=user, day=day, section=section, recipe=recipe)
    logs = [
        FoodLog(user=user, day=day, section=section, food_item=ingredient.food_item,
                grams=max(1, round(ingredient.grams)), recipe=recipe)
        for ingredient in recipe.ingredient_list()
    ]
    FoodLog.objects.bulk_create(logs)
    return len(logs)


@transaction.atomic
def clear_section(user, day: date, section: Section) -> int:
    """
    Removes all logs and the recipe from a meal. Returns the number of removed logs.
    """
    MealRecipe.objects.filter(user=user, day=day, section=section).delete()
    count, _ = FoodLog.objects.filter(user=user, day=day, section=section).delete()
    return count

import random
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from common.dates import today
from diary.models import FoodLog, MealRecipe, NutritionGoal, Section
from diary.services import add_recipe
from foods.models import FoodItem
from recipes.models import Recipe, RecipeIngredient
from weights.models import WeightLog


# Typical values per 100 gram: kcal, carbs, fat, protein. Not verified: they are typical values, not a label.
FOODS = {
    "Rolled oats": (379, 67.7, 6.5, 13.2),
    "Semi-skimmed milk": (46, 4.8, 1.5, 3.4),
    "Banana": (89, 22.8, 0.3, 1.1),
    "Apple": (52, 13.8, 0.2, 0.3),
    "Whole wheat bread": (247, 41.3, 3.4, 13.0),
    "Gouda cheese": (356, 2.2, 27.4, 24.9),
    "Peanut butter": (588, 20.0, 50.0, 25.0),
    "Egg, boiled": (155, 1.1, 10.6, 12.6),
    "Chicken breast, cooked": (165, 0.0, 3.6, 31.0),
    "Brown rice, cooked": (123, 25.6, 1.0, 2.7),
    "Broccoli, cooked": (35, 7.2, 0.4, 2.4),
    "Greek yoghurt": (97, 3.9, 5.0, 9.0),
    "Olive oil": (884, 0.0, 100.0, 0.0),
    "Pasta, cooked": (158, 30.9, 0.9, 5.8),
    "Tomato sauce": (29, 5.3, 0.2, 1.3),
    "Dark chocolate 70%": (598, 45.9, 42.6, 7.8),
}

RECIPES = {
    "Porridge with banana": [("Rolled oats", 60), ("Semi-skimmed milk", 250), ("Banana", 100)],
    "Chicken, rice and broccoli": [("Chicken breast, cooked", 150), ("Brown rice, cooked", 200),
                                   ("Broccoli, cooked", 150), ("Olive oil", 10)],
}


def user_data(user) -> dict[str, int]:
    """
    How many rows of each kind the user has, by a label to show before deleting them.
    """
    return {
        "diary logs": FoodLog.objects.filter(user=user).count(),
        "meal recipes": MealRecipe.objects.filter(user=user).count(),
        "foods": FoodItem.objects.filter(owner=user).count(),
        "recipes": Recipe.objects.filter(owner=user).count(),
        "weights": WeightLog.objects.filter(user=user).count(),
        "nutrition goals": NutritionGoal.objects.filter(user=user).count(),
    }


def used_by_others(user) -> dict[str, int]:
    """
    Rows of other users that point at foods or recipes of this user. Foods and recipes were shared before they had
    owners, so this happens. Deleting would remove or change those rows, so the command refuses instead.
    """
    counts = {
        "diary logs of other users with these foods": FoodLog.objects.filter(food_item__owner=user)
                                                                     .exclude(user=user).count(),
        "diary logs of other users from these recipes": FoodLog.objects.filter(recipe__owner=user)
                                                                       .exclude(user=user).count(),
        "meals of other users with these recipes": MealRecipe.objects.filter(recipe__owner=user)
                                                                     .exclude(user=user).count(),
        "recipes of other users with these foods": RecipeIngredient.objects.filter(food_item__owner=user)
                                                                           .exclude(recipe__owner=user)
                                                                           .values("recipe").distinct().count(),
    }
    return {label: count for label, count in counts.items() if count}


def delete_user_data(user) -> None:
    # Logs first: they protect the foods they point at
    FoodLog.objects.filter(user=user).delete()
    MealRecipe.objects.filter(user=user).delete()
    Recipe.objects.filter(owner=user).delete()  # and their ingredients
    FoodItem.objects.filter(owner=user).delete()
    WeightLog.objects.filter(user=user).delete()
    NutritionGoal.objects.filter(user=user).delete()


class Command(BaseCommand):
    help = (
        "Replaces all data of one user with demo data: foods, recipes, a diary from three days ago up to today and "
        "two months of weights up to today. Asks before deleting what the user has."
    )

    def add_arguments(self, parser):
        parser.add_argument("--user", required=True, help="Username to replace the data of")
        parser.add_argument("--noinput", "--no-input", action="store_false", dest="interactive",
                            help="Delete the user's data without asking")

    def handle(self, *args, **options):
        try:
            user = get_user_model().objects.get(username=options["user"])
        except get_user_model().DoesNotExist as error:
            raise CommandError(f"No user named {options['user']}") from error
        username = user.get_username()

        others = used_by_others(user)
        if others:
            lines = "\n".join(f"  {count} {label}" for label, count in others.items())
            raise CommandError(f"Nothing deleted: other users use foods or recipes of {username}:\n{lines}")

        existing = {label: count for label, count in user_data(user).items() if count}
        if existing and options["interactive"]:
            self.stdout.write(f"This deletes all data of {username}:")
            for label, count in existing.items():
                self.stdout.write(f"  {count} {label}")
            answer = input("Type 'yes' to delete it and add the demo data: ")
            if answer.strip().lower() != "yes":
                raise CommandError("Cancelled, nothing was deleted")

        with transaction.atomic():
            delete_user_data(user)
            self.add_demo_data(user)
        self.stdout.write(self.style.SUCCESS(f"Demo data ready for {username}"))

    def add_demo_data(self, user) -> None:
        foods = {
            title: FoodItem.objects.create(owner=user, title=title, calories=calories / 100, carbs=carbs / 100,
                                           fat=fat / 100, protein=protein / 100)
            for title, (calories, carbs, fat, protein) in FOODS.items()
        }
        recipes = {}
        for title, ingredients in RECIPES.items():
            recipes[title] = Recipe.objects.create(owner=user, title=title)
            for food_title, grams in ingredients:
                RecipeIngredient.objects.create(recipe=recipes[title], food_item=foods[food_title], grams=grams)

        random.seed(42)
        current = today()
        for offset in range(3, -1, -1):
            day = current - timedelta(days=offset)
            add_recipe(user, day, Section.BREAKFAST, recipes["Porridge with banana"])
            for title, grams in [("Whole wheat bread", 70), ("Gouda cheese", 30), ("Apple", 150)]:
                FoodLog.objects.create(user=user, day=day, section=Section.LUNCH, food_item=foods[title], grams=grams)
            if offset:  # today's dinner and snacks are still to come
                add_recipe(user, day, Section.DINNER, recipes["Chicken, rice and broccoli"])
                FoodLog.objects.create(user=user, day=day, section=Section.SNACKS,
                                       food_item=foods["Dark chocolate 70%"], grams=random.choice([15, 20, 25]))

        weight = 84.0
        for offset in range(60, -1, -1):
            weight += random.uniform(-0.35, 0.25)
            # Some days are skipped, like in real life, but today has a weight
            if random.random() < 0.7 or offset == 0:
                WeightLog.objects.create(user=user, day=current - timedelta(days=offset),
                                         weight=Decimal(f"{weight:.1f}"))

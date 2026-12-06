import random
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from common.dates import today
from diary.models import FoodLog, Section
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


class Command(BaseCommand):
    help = "Adds demo foods and recipes for one user, with a few diary days and two months of weights."

    def add_arguments(self, parser):
        parser.add_argument("--user", required=True, help="Username to add the demo foods, recipes, diary and weights for")

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            user = get_user_model().objects.get(username=options["user"])
        except get_user_model().DoesNotExist as error:
            raise CommandError(f"No user named {options['user']}") from error

        foods = {}
        for title, (calories, carbs, fat, protein) in FOODS.items():
            foods[title], _ = FoodItem.objects.get_or_create(owner=user, title=title, defaults={
                "calories": calories / 100, "carbs": carbs / 100, "fat": fat / 100, "protein": protein / 100,
            })
        recipes = {}
        for title, ingredients in RECIPES.items():
            recipe, created = Recipe.objects.get_or_create(owner=user, title=title)
            if created:
                for food_title, grams in ingredients:
                    RecipeIngredient.objects.create(recipe=recipe, food_item=foods[food_title], grams=grams)
            recipes[title] = recipe

        random.seed(42)
        current = today()
        if not FoodLog.objects.filter(user=user).exists():
            for offset in range(3, -1, -1):
                day = current - timedelta(days=offset)
                add_recipe(user, day, Section.BREAKFAST, recipes["Porridge with banana"])
                for title, grams in [("Whole wheat bread", 70), ("Gouda cheese", 30), ("Apple", 150)]:
                    FoodLog.objects.create(user=user, day=day, section=Section.LUNCH, food_item=foods[title],
                                           grams=grams)
                if offset:  # today's dinner and snacks are still to come
                    add_recipe(user, day, Section.DINNER, recipes["Chicken, rice and broccoli"])
                    FoodLog.objects.create(user=user, day=day, section=Section.SNACKS,
                                           food_item=foods["Dark chocolate 70%"], grams=random.choice([15, 20, 25]))

        if not WeightLog.objects.filter(user=user).exists():
            weight = 84.0
            for offset in range(60, -1, -1):
                weight += random.uniform(-0.35, 0.25)
                if random.random() < 0.7:  # some days are skipped, like in real life
                    WeightLog.objects.create(user=user, day=current - timedelta(days=offset),
                                             weight=Decimal(f"{weight:.1f}"))

        self.stdout.write(self.style.SUCCESS(f"Demo data ready for {user.get_username()}"))

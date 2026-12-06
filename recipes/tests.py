import json

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from foods.models import FoodItem
from recipes.models import Recipe, RecipeIngredient


HTMX = {"HX-Request": "true"}


@override_settings(NUTRITION_ESTIMATOR="none")
class RecipeViewsTest(TestCase):

    def setUp(self):
        super().setUp()
        self.user = get_user_model().objects.create_user("cook", password="secret-pass-123")
        self.client.force_login(self.user)
        self.oats = FoodItem.objects.create(title="Oats", calories=3.8, carbs=0.6, fat=0.07, protein=0.13)

    def test_create_and_search(self):
        response = self.client.post("/recipes/new/", {"title": "Porridge", "instructions": "Cook it."}, headers=HTMX)
        self.assertEqual(json.loads(response["HX-Location"])["path"], "/recipes/porridge/")
        self.assertContains(self.client.get("/recipes/"), "Porridge")
        response = self.client.get("/recipes/?q=xyz", headers={**HTMX, "HX-Target": "recipe-results"})
        self.assertContains(response, "No recipes match")
        self.assertEqual(Recipe.objects.create(title="New").slug, "new-2")

    def test_ingredients(self):
        recipe = Recipe.objects.create(title="Porridge")
        response = self.client.get("/recipes/porridge/ingredients/?q=oat",
                                   headers={**HTMX, "HX-Target": "recipe-food-results"})
        self.assertContains(response, "Oats")
        response = self.client.post("/recipes/porridge/ingredients/add/", {"food_item": self.oats.pk}, headers=HTMX)
        self.assertContains(response, 'id="recipe-ingredients"')
        self.assertContains(response, "380 kcal")
        response = self.client.post("/recipes/porridge/ingredients/add/", {"food_item": self.oats.pk}, headers=HTMX)
        self.assertIn("already", json.loads(response["HX-Trigger"])["toast"])
        ingredient = RecipeIngredient.objects.get(recipe=recipe)
        response = self.client.post(f"/recipes/ingredients/{ingredient.pk}/grams/", {"grams": 50}, headers=HTMX)
        self.assertContains(response, "190 kcal")
        response = self.client.post(f"/recipes/ingredients/{ingredient.pk}/delete/", headers=HTMX)
        self.assertContains(response, "No ingredients yet")
        # A food with its own default quantity is added with that
        self.oats.default_quantity = 37.5
        self.oats.save()
        self.client.post("/recipes/porridge/ingredients/add/", {"food_item": self.oats.pk}, headers=HTMX)
        self.assertEqual(RecipeIngredient.objects.get(recipe=recipe).grams, 37.5)

    def test_new_ingredient(self):
        Recipe.objects.create(title="Porridge")
        response = self.client.get("/recipes/porridge/ingredients/", headers=HTMX)
        self.assertContains(response, 'hx-get="/recipes/porridge/ingredients/new-food/"')  # always there
        response = self.client.post("/recipes/porridge/ingredients/new-food/", {
            "title": "Honey", "calories_per_100g": 304, "carbs_per_100g": 82, "fat_per_100g": 0,
            "protein_per_100g": 0.3,
        }, headers=HTMX)
        self.assertContains(response, "Honey")
        self.assertEqual(RecipeIngredient.objects.get(food_item__title="Honey").grams, 100)
        self.client.post("/recipes/porridge/ingredients/new-food/", {"title": "Cinnamon", "default_quantity": "2.5"},
                         headers=HTMX)
        self.assertEqual(RecipeIngredient.objects.get(food_item__title="Cinnamon").grams, 2.5)

    def test_detail_and_delete(self):
        Recipe.objects.create(title="Porridge")
        response = self.client.get("/recipes/porridge/")
        self.assertContains(response, "Ingredients")
        response = self.client.post("/recipes/porridge/", {"title": "Oat porridge", "instructions": "Stir."})
        self.assertContains(response, "Oat porridge")
        response = self.client.post("/recipes/porridge/delete/", headers=HTMX)
        self.assertFalse(Recipe.objects.exists())

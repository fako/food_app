import json
from datetime import date, timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from common.dates import today

from diary import services
from diary.models import FoodLog, MealRecipe, NutritionGoal, Section
from foods.models import FoodItem
from recipes.models import Recipe, RecipeIngredient
from weights.models import WeightLog


DAY = date(2026, 11, 28)
HTMX = {"HX-Request": "true"}


class DiaryFixtures(TestCase):

    def setUp(self):
        super().setUp()
        self.user = get_user_model().objects.create_user("eater", password="secret-pass-123")
        self.other = get_user_model().objects.create_user("other", password="secret-pass-123")
        self.client.force_login(self.user)
        self.apple = FoodItem.objects.create(owner=self.user, title="Apple",
                                             calories=0.52, carbs=0.14, fat=0.002, protein=0.003)
        self.oats = FoodItem.objects.create(owner=self.user, title="Oats",
                                            calories=3.8, carbs=0.6, fat=0.07, protein=0.13)
        self.milk = FoodItem.objects.create(owner=self.user, title="Milk",
                                            calories=0.46, carbs=0.05, fat=0.015, protein=0.035)
        self.porridge = Recipe.objects.create(owner=self.user, title="Porridge")
        RecipeIngredient.objects.create(recipe=self.porridge, food_item=self.oats, grams=60)
        RecipeIngredient.objects.create(recipe=self.porridge, food_item=self.milk, grams=250.4)


class ServicesTest(DiaryFixtures):

    def test_budgets(self):
        NutritionGoal.objects.create(user=self.user, calories=500, carbs=100, fat=10, protein=50)
        services.add_food(self.user, DAY, Section.BREAKFAST, self.oats)  # 380 kcal
        services.add_food(self.user, DAY, Section.LUNCH, self.apple, grams=200)  # 104 kcal
        services.add_food(self.other, DAY, Section.LUNCH, self.oats)  # not ours
        diary_day = services.get_diary_day(self.user, DAY)
        budget = diary_day.calories_budget
        self.assertAlmostEqual(budget.used, 484)
        self.assertAlmostEqual(budget.left, 16)
        self.assertFalse(budget.is_over)
        self.assertEqual(budget.percent, 96.8)
        fat = diary_day.macro_budgets[1]
        self.assertEqual(fat.label, "Fat")
        self.assertAlmostEqual(fat.left, 2.6)  # 7 g from oats and 0.4 g from apple, of 10 g
        self.assertFalse(fat.is_over)
        services.add_food(self.user, DAY, Section.SNACKS, self.oats)
        self.assertTrue(services.get_diary_day(self.user, DAY).calories_budget.is_over)
        self.assertEqual(services.get_diary_day(self.user, DAY).calories_budget.percent, 100.0)

    def test_add_recipe_replaces_previous(self):
        apple_recipe = Recipe.objects.create(owner=self.user, title="Apple snack")
        RecipeIngredient.objects.create(recipe=apple_recipe, food_item=self.apple, grams=150)
        services.add_food(self.user, DAY, Section.BREAKFAST, self.apple, grams=80)
        self.assertEqual(services.add_recipe(self.user, DAY, Section.BREAKFAST, self.porridge), 2)
        logs = FoodLog.objects.filter(user=self.user, day=DAY, section="breakfast")
        self.assertEqual(sorted((log.food_item.title, log.grams) for log in logs),
                         [("Apple", 80), ("Milk", 250), ("Oats", 60)])
        services.add_recipe(self.user, DAY, Section.BREAKFAST, apple_recipe)
        self.assertEqual(sorted((log.food_item.title, log.grams) for log in logs.all()),
                         [("Apple", 80), ("Apple", 150)])
        self.assertEqual(MealRecipe.objects.get(user=self.user, day=DAY, section="breakfast").recipe, apple_recipe)

    def test_copy_and_clear(self):
        services.add_recipe(self.user, DAY, Section.BREAKFAST, self.porridge)
        services.add_food(self.user, DAY, Section.BREAKFAST, self.apple)
        to_day = date(2026, 11, 29)
        self.assertEqual(services.copy_section(self.user, DAY, Section.BREAKFAST, to_day), 3)
        self.assertEqual(FoodLog.objects.filter(user=self.user, day=to_day, section="breakfast").count(), 3)
        self.assertTrue(MealRecipe.objects.filter(user=self.user, day=to_day, section="breakfast").exists())
        self.assertEqual(services.clear_section(self.user, DAY, Section.BREAKFAST), 3)
        self.assertFalse(FoodLog.objects.filter(user=self.user, day=DAY).exists())
        self.assertFalse(MealRecipe.objects.filter(user=self.user, day=DAY).exists())
        # Editing the logs of a recipe never changes the recipe
        self.assertEqual(self.porridge.recipe_ingredients.count(), 2)

    def test_recent_food_items(self):
        services.add_food(self.user, DAY, Section.BREAKFAST, self.oats)
        services.add_food(self.user, DAY, Section.LUNCH, self.apple)
        services.add_food(self.user, DAY, Section.DINNER, self.oats)
        services.add_food(self.other, DAY, Section.DINNER, self.milk)
        self.assertEqual(services.recent_food_items(self.user), [self.oats, self.apple])
        # A log can point at a food of someone else (foods used to be shared): it is not offered again
        pear = FoodItem.objects.create(owner=self.other, title="Pear")
        services.add_food(self.other, DAY, Section.DINNER, pear)
        self.assertEqual(services.recent_food_items(self.other), [pear])


@override_settings(NUTRITION_ESTIMATOR="none")
class DiaryViewsTest(DiaryFixtures):

    def test_day_page(self):
        services.add_food(self.user, DAY, Section.LUNCH, self.apple, grams=150)
        response = self.client.get("/diary/2026-11-28/")
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        for label in ["Breakfast", "Lunch", "Dinner", "Snacks", "Apple", "150 g", "78 kcal"]:
            self.assertIn(label, content)
        self.assertIn('href="/foods/apple/"', content)  # a logged food opens its edit page
        self.assertNotIn('aria-label="Verified"', content)
        self.apple.verify()
        self.apple.save()
        self.assertContains(self.client.get("/diary/2026-11-28/"), 'aria-label="Verified"')
        self.assertEqual(self.client.get("/diary/").status_code, 200)
        self.assertEqual(self.client.get("/diary/2026-02-30/").status_code, 404)
        self.assertEqual(self.client.get("/diary/2026-11-28/brunch/foods/").status_code, 404)

    def test_add_food_flow(self):
        response = self.client.get("/diary/2026-11-28/lunch/foods/", headers=HTMX)
        self.assertContains(response, "Add to Lunch")
        response = self.client.get("/diary/2026-11-28/lunch/foods/?q=app",
                                   headers={**HTMX, "HX-Target": "diary-food-results"})
        self.assertContains(response, "Apple")
        self.assertNotContains(response, "Oats")
        response = self.client.post("/diary/2026-11-28/lunch/add/", {"food_item": self.apple.pk}, headers=HTMX)
        self.assertContains(response, 'id="section-lunch"')
        self.assertContains(response, 'id="day-summary"')
        self.assertContains(response, 'hx-swap-oob="true"')
        self.assertTrue(json.loads(response["HX-Trigger"])["closeSheet"])
        log = FoodLog.objects.get(user=self.user)
        self.assertEqual((log.day, log.section, log.grams), (DAY, "lunch", 100))
        # A food with its own default quantity is logged with that, rounded to whole grams
        self.oats.default_quantity = 42.6
        self.oats.save()
        self.client.post("/diary/2026-11-28/lunch/add/", {"food_item": self.oats.pk}, headers=HTMX)
        self.assertEqual(FoodLog.objects.get(user=self.user, food_item=self.oats).grams, 43)

    def test_switch_between_food_and_recipe_search(self):
        response = self.client.get("/diary/2026-11-28/lunch/foods/", headers=HTMX)
        self.assertContains(response, 'hx-get="/diary/2026-11-28/lunch/recipes/?from=foods"')
        response = self.client.get("/diary/2026-11-28/lunch/recipes/?from=foods", headers=HTMX)
        self.assertContains(response, "Add recipe to Lunch")
        self.assertContains(response, 'hx-get="/diary/2026-11-28/lunch/foods/"')
        # Opened from the meal's menu there is no food search to go back to
        response = self.client.get("/diary/2026-11-28/lunch/recipes/", headers=HTMX)
        self.assertNotContains(response, 'hx-get="/diary/2026-11-28/lunch/foods/"')

    def test_new_food_flow(self):
        response = self.client.get("/diary/2026-11-28/dinner/foods/", headers=HTMX)
        self.assertContains(response, 'hx-get="/diary/2026-11-28/dinner/new-food/"')  # always there
        response = self.client.get("/diary/2026-11-28/dinner/new-food/?title=Lasagna", headers=HTMX)
        self.assertContains(response, 'value="Lasagna"')
        response = self.client.post("/diary/2026-11-28/dinner/new-food/", {"title": ""}, headers=HTMX)
        self.assertEqual(response["HX-Retarget"], "#sheet-body")
        # Only a title is fine
        response = self.client.post("/diary/2026-11-28/dinner/new-food/", {"title": "Mystery stew"}, headers=HTMX)
        self.assertContains(response, "Mystery stew")
        self.assertContains(response, "No nutrition values yet")
        # Verify saves, verifies and logs
        response = self.client.post("/diary/2026-11-28/dinner/new-food/", {"title": "Soup", "action": "verify"},
                                    headers=HTMX)
        self.assertEqual(response["HX-Retarget"], "#sheet-body")
        response = self.client.post("/diary/2026-11-28/dinner/new-food/", {
            "title": "Lasagna", "calories_per_100g": 135, "carbs_per_100g": 12, "fat_per_100g": 6,
            "protein_per_100g": 8, "action": "verify",
        }, headers=HTMX)
        self.assertContains(response, "Lasagna")
        log = FoodLog.objects.get(user=self.user, food_item__title="Lasagna")
        self.assertTrue(log.food_item.is_verified)
        self.assertEqual(log.grams, 100)
        self.client.post("/diary/2026-11-28/dinner/new-food/", {"title": "Egg", "default_quantity": "55"},
                         headers=HTMX)
        self.assertEqual(FoodLog.objects.get(user=self.user, food_item__title="Egg").grams, 55)

    def test_grams_and_delete(self):
        log = services.add_food(self.user, DAY, Section.LUNCH, self.apple)
        response = self.client.get(f"/diary/logs/{log.pk}/grams/", headers=HTMX)
        self.assertContains(response, 'name="grams"')
        response = self.client.post(f"/diary/logs/{log.pk}/grams/", {"grams": "250"}, headers=HTMX)
        self.assertContains(response, "250 g")
        log.refresh_from_db()
        self.assertEqual(log.grams, 250)
        self.client.post(f"/diary/logs/{log.pk}/grams/", {"grams": "0"}, headers=HTMX)
        log.refresh_from_db()
        self.assertEqual(log.grams, 250)
        self.client.post(f"/diary/logs/{log.pk}/delete/", headers=HTMX)
        self.assertFalse(FoodLog.objects.filter(pk=log.pk).exists())

    def test_other_users_logs_are_not_reachable(self):
        log = services.add_food(self.other, DAY, Section.LUNCH, self.apple)
        self.assertEqual(self.client.post(f"/diary/logs/{log.pk}/delete/", headers=HTMX).status_code, 404)
        self.assertEqual(self.client.post(f"/diary/logs/{log.pk}/grams/", {"grams": 5}).status_code, 404)
        self.assertNotContains(self.client.get("/diary/2026-11-28/"), "Apple")

    def test_other_users_foods_and_recipes_are_not_reachable(self):
        pear = FoodItem.objects.create(owner=self.other, title="Pear")
        stew = Recipe.objects.create(owner=self.other, title="Stew")
        response = self.client.get("/diary/2026-11-28/lunch/foods/?q=pear",
                                   headers={**HTMX, "HX-Target": "diary-food-results"})
        self.assertNotContains(response, "Pear</span>")
        response = self.client.get("/diary/2026-11-28/lunch/recipes/?q=stew",
                                   headers={**HTMX, "HX-Target": "diary-recipe-results"})
        self.assertNotContains(response, "Stew")
        response = self.client.post("/diary/2026-11-28/lunch/add/", {"food_item": pear.pk}, headers=HTMX)
        self.assertEqual(response.status_code, 404)
        response = self.client.post("/diary/2026-11-28/lunch/recipe/", {"recipe": stew.pk}, headers=HTMX)
        self.assertEqual(response.status_code, 404)
        self.assertFalse(FoodLog.objects.filter(user=self.user).exists())
        # A food created while logging belongs to the person logging it
        self.client.post("/diary/2026-11-28/lunch/new-food/", {"title": "Pear"}, headers=HTMX)
        self.assertEqual(FoodLog.objects.get(user=self.user).food_item.owner, self.user)

    def test_copy_view(self):
        services.add_food(self.user, DAY, Section.LUNCH, self.apple)
        response = self.client.get("/diary/calendar/?mode=copy&day=2026-11-28&section=lunch", headers=HTMX)
        self.assertContains(response, "Copy lunch to")
        self.assertContains(response, 'value="lunch" class="peer sr-only"\n                           checked')
        response = self.client.get("/diary/calendar/?mode=copy&day=2026-11-28&section=lunch&to_section=dinner",
                                   headers=HTMX)
        self.assertContains(response, 'value="dinner" class="peer sr-only"\n                           checked')
        # The toast labels days relative to today, so pin today
        with mock.patch("common.dates.today", return_value=DAY):
            response = self.client.post("/diary/2026-11-28/lunch/copy/", {"to": "2026-12-01"}, headers=HTMX)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(json.loads(response["HX-Trigger"])["toast"], "Copied 1 item to lunch Tue 1st Dec")
        self.assertEqual(FoodLog.objects.filter(day=date(2026, 12, 1), section="lunch").count(), 1)
        response = self.client.post("/diary/2026-11-28/lunch/copy/", {"to": "2026-11-28"}, headers=HTMX)
        self.assertNotIn("closeSheet", json.loads(response["HX-Trigger"]))
        # Another meal: yesterday's lunch becomes today's dinner
        response = self.client.post("/diary/2026-11-28/lunch/copy/", {"to": "2026-12-02", "to_section": "dinner"},
                                    headers=HTMX)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(FoodLog.objects.filter(day=date(2026, 12, 2), section="dinner").count(), 1)
        # Another meal on the day that is on screen updates that meal in place
        response = self.client.post("/diary/2026-11-28/lunch/copy/", {"to": "2026-11-28", "to_section": "snacks"},
                                    headers=HTMX)
        self.assertContains(response, 'id="section-snacks"')
        self.assertEqual(response.content.decode().count('hx-swap-oob="true"'), 2)
        self.assertEqual(FoodLog.objects.filter(day=DAY, section="snacks").count(), 1)

    def test_calendar(self):
        services.add_food(self.user, date(2026, 11, 3), Section.LUNCH, self.apple)
        response = self.client.get("/diary/calendar/?day=2026-11-28", headers=HTMX)
        self.assertContains(response, 'href="/diary/2026-11-03/"')
        self.assertContains(response, "November")
        response = self.client.get("/diary/calendar/?day=2026-11-28&year=2026&month=11&step=next", headers=HTMX)
        self.assertContains(response, 'href="/diary/2026-12-31/"')
        response = self.client.get("/diary/calendar/?day=2026-11-28&year=2026&month=13", headers=HTMX)
        self.assertEqual(response.status_code, 200)

    def test_recipe_and_clear_views(self):
        response = self.client.get("/diary/2026-11-28/breakfast/recipes/", headers=HTMX)
        self.assertContains(response, "Porridge")
        response = self.client.post("/diary/2026-11-28/breakfast/recipe/", {"recipe": self.porridge.pk}, headers=HTMX)
        self.assertContains(response, "Recipe: Porridge")
        self.assertContains(response, 'href="/recipes/porridge/"')
        response = self.client.get("/diary/2026-11-28/breakfast/recipes/", headers=HTMX)
        self.assertContains(response, "replaces it")
        response = self.client.get("/diary/2026-11-28/breakfast/clear/", headers=HTMX)
        self.assertContains(response, "This deletes 2 logged items")
        response = self.client.post("/diary/2026-11-28/breakfast/clear/", headers=HTMX)
        self.assertNotContains(response, "Recipe: Porridge")
        self.assertEqual(json.loads(response["HX-Trigger"])["toast"], "Cleared 2 items")

    def test_budget_and_goals(self):
        response = self.client.get("/diary/2026-11-28/budget/", headers=HTMX)
        self.assertContains(response, "Remaining budget")
        self.assertContains(response, "goal 2,000")
        response = self.client.post("/diary/2026-11-28/goals/", {
            "calories": 1800, "carbs": 200, "fat": 60, "protein": 120,
        }, headers=HTMX)
        self.assertContains(response, "goal 1,800")
        self.assertContains(response, 'hx-swap-oob="true"')
        self.assertEqual(NutritionGoal.objects.get(user=self.user).protein, 120)


class DemoDataTest(DiaryFixtures):

    def demo_data(self, *args, answer=None):
        out = StringIO()
        with mock.patch("builtins.input", return_value=answer) as ask:
            call_command("demo_data", "--user", "eater", *args, stdout=out)
        return out.getvalue(), ask

    def test_replaces_data_of_the_user_after_confirmation(self):
        services.add_food(self.user, DAY, Section.LUNCH, self.apple)
        services.add_recipe(self.user, DAY, Section.BREAKFAST, self.porridge)
        WeightLog.objects.create(user=self.user, day=DAY, weight=80)
        NutritionGoal.objects.create(user=self.user, calories=1500)
        other_log = services.add_food(self.other, DAY, Section.LUNCH,
                                      FoodItem.objects.create(owner=self.other, title="Pear"))
        out, ask = self.demo_data(answer="yes")
        ask.assert_called_once()
        self.assertIn("3 foods", out)
        self.assertIn("Demo data ready for eater", out)
        # Nothing old is left, the goals are back to the defaults
        self.assertFalse(FoodItem.objects.filter(owner=self.user, title__in=["Oats", "Milk"]).exists())
        self.assertFalse(Recipe.objects.filter(owner=self.user, title="Porridge").exists())
        self.assertFalse(FoodLog.objects.filter(user=self.user, day=DAY).exists())
        self.assertEqual(NutritionGoal.for_user(self.user).calories, 2000)
        # The demo diary ends today, and today has a weight
        current = today()
        days = set(FoodLog.objects.filter(user=self.user).values_list("day", flat=True))
        self.assertEqual(days, {current - timedelta(days=offset) for offset in range(4)})
        self.assertTrue(MealRecipe.objects.filter(user=self.user, day=current, section="breakfast").exists())
        self.assertFalse(FoodLog.objects.filter(user=self.user, day=current, section="dinner").exists())
        self.assertEqual(WeightLog.objects.filter(user=self.user).first().day, current)
        self.assertEqual(FoodItem.objects.filter(owner=self.user).count(), 16)
        # Other users keep their data
        self.assertTrue(FoodLog.objects.filter(pk=other_log.pk).exists())
        # Running again replaces the demo data instead of adding to it
        self.demo_data(answer="yes")
        self.assertEqual(FoodItem.objects.filter(owner=self.user).count(), 16)
        self.assertEqual(FoodLog.objects.filter(user=self.user, day=current).count(), 6)  # breakfast and lunch

    def test_cancel_deletes_nothing(self):
        services.add_food(self.user, DAY, Section.LUNCH, self.apple)
        for answer in ("no", "", "y"):
            with self.assertRaisesMessage(CommandError, "Cancelled"):
                self.demo_data(answer=answer)
        self.assertTrue(FoodLog.objects.filter(user=self.user, day=DAY).exists())
        self.assertEqual(FoodItem.objects.filter(owner=self.user).count(), 3)

    def test_no_question_without_data_or_with_noinput(self):
        Recipe.objects.filter(owner=self.user).delete()
        FoodItem.objects.filter(owner=self.user).delete()
        _, ask = self.demo_data()
        ask.assert_not_called()
        _, ask = self.demo_data("--no-input")
        ask.assert_not_called()
        self.assertEqual(FoodItem.objects.filter(owner=self.user).count(), 16)

    def test_refuses_when_other_users_use_the_data(self):
        # From before foods had owners: someone else logged a food of this user
        services.add_food(self.other, DAY, Section.LUNCH, self.apple)
        with self.assertRaisesMessage(CommandError, "1 diary logs of other users with these foods"):
            self.demo_data("--no-input")
        self.assertTrue(FoodItem.objects.filter(pk=self.apple.pk).exists())
        self.assertTrue(FoodLog.objects.filter(user=self.other).exists())

    def test_unknown_user(self):
        with self.assertRaisesMessage(CommandError, "No user named nobody"):
            call_command("demo_data", "--user", "nobody")

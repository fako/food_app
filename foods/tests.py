import json
from unittest import mock

import requests
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from diary.models import FoodLog
from foods.forms import FoodItemForm
from foods.models import FoodItem
from foods.nutrition import (NoNutritionEstimator, NutritionEstimate, NutritionEstimateError,
                             OpenAINutritionEstimator, get_nutrition_estimator)


def food_form_data(title="Apple", calories=52, carbs=13.8, fat=0.2, protein=0.3, **extra):
    return {
        "title": title,
        "calories_per_100g": "" if calories is None else calories,
        "carbs_per_100g": "" if carbs is None else carbs,
        "fat_per_100g": "" if fat is None else fat,
        "protein_per_100g": "" if protein is None else protein,
        **extra,
    }


class FakeEstimator(NoNutritionEstimator):
    name = "fake"
    label = "Fake"

    def is_available(self) -> bool:
        return True

    def estimate(self, title: str) -> NutritionEstimate:
        if not title:
            raise NutritionEstimateError("Give the food a name first.")
        return NutritionEstimate(calories=89, carbs=22.8, fat=0.3, protein=1.1)


class FoodItemModelTest(TestCase):

    def test_search_ranks_prefix_first(self):
        FoodItem.objects.create(title="Pineapple")
        FoodItem.objects.create(title="Apple pie")
        FoodItem.objects.create(title="Apple")
        self.assertEqual([item.title for item in FoodItem.objects.search("apple")],
                         ["Apple", "Apple pie", "Pineapple"])
        self.assertEqual([item.title for item in FoodItem.objects.search("pie apple")], ["Apple pie"])

    def test_title_starts_with_capital(self):
        self.assertEqual(FoodItem.objects.create(title="  greek  yoghurt ").title, "Greek yoghurt")
        self.assertEqual(FoodItem.objects.create(title="iJsbergsla").title, "IJsbergsla")
        form = FoodItemForm(food_form_data(title="banana"))
        self.assertTrue(form.is_valid())
        self.assertEqual(form.save().title, "Banana")

    def test_nutrients(self):
        item = FoodItem(title="Rice", calories=1.3, carbs=0.28, fat=0.003, protein=0.027)
        self.assertAlmostEqual(item.nutrients(150).calories, 195)
        self.assertAlmostEqual(item.per_100g.carbs, 28)


class FoodItemFormTest(TestCase):

    def test_stores_per_gram(self):
        form = FoodItemForm(food_form_data())
        self.assertTrue(form.is_valid(), form.errors)
        item = form.save()
        self.assertAlmostEqual(item.calories, 0.52)
        self.assertAlmostEqual(item.carbs, 0.138)
        self.assertFalse(item.is_verified)

    def test_shows_per_100g(self):
        item = FoodItem.objects.create(title="Apple", calories=0.52, carbs=0.138)
        form = FoodItemForm(instance=item)
        self.assertEqual(form.initial["calories_per_100g"], 52.0)

    def test_values_are_optional(self):
        form = FoodItemForm(food_form_data(title="Mystery stew", calories=None, carbs=None, fat=None, protein=None))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertFalse(form.can_verify)
        item = form.save()
        self.assertIsNone(item.calories)
        self.assertTrue(item.per_100g.is_empty)
        self.assertEqual(item.nutrients(150).calories, None)
        form = FoodItemForm(food_form_data(calories=120, carbs=None, fat=None, protein=None), instance=item)
        self.assertTrue(form.is_valid())
        self.assertAlmostEqual(form.save().calories, 1.2)
        self.assertEqual(FoodItemForm(instance=item).initial["carbs_per_100g"], None)

    def test_verify_needs_all_values(self):
        form = FoodItemForm(food_form_data(protein=None), verify=True)
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors["protein_per_100g"], ["Needed to verify"])

    def test_verification(self):
        user = get_user_model().objects.create_user("checker")
        item = FoodItemForm(food_form_data(), verify=True).save(user=user)
        self.assertTrue(item.is_verified)
        self.assertEqual(item.verified_by, user)
        # Saving without changes keeps it verified, even though the form rounds to one decimal
        item.calories = 0.52345
        item.save()
        form = FoodItemForm(food_form_data(calories=52.3), instance=item)
        self.assertTrue(form.is_valid())
        self.assertTrue(form.save().is_verified)
        item.refresh_from_db()
        self.assertAlmostEqual(item.calories, 0.52345)
        # Changing a value removes the verification
        form = FoodItemForm(food_form_data(calories=60), instance=item)
        self.assertTrue(form.is_valid())
        item = form.save()
        self.assertFalse(item.is_verified)
        self.assertIsNone(item.verified_by)

    def test_validation(self):
        form = FoodItemForm(food_form_data(calories=-1))
        self.assertFalse(form.is_valid())
        self.assertIn("calories_per_100g", form.errors)


class EstimatorSelectionTest(TestCase):

    @override_settings(NUTRITION_ESTIMATOR="openai", OPENAI_API_KEY=None)
    def test_unavailable_falls_back(self):
        self.assertIsInstance(get_nutrition_estimator(), NoNutritionEstimator)

    @override_settings(NUTRITION_ESTIMATOR="openai", OPENAI_API_KEY="sk-test")
    def test_openai(self):
        self.assertIsInstance(get_nutrition_estimator(), OpenAINutritionEstimator)

    @override_settings(NUTRITION_ESTIMATOR="unknown")
    def test_unknown(self):
        self.assertIsInstance(get_nutrition_estimator(), NoNutritionEstimator)


def openai_response(prepared: requests.PreparedRequest, content: dict, finish_reason: str = "stop"):
    response = requests.Response()
    response.status_code = 200
    response.headers["Content-Type"] = "application/json"
    response._content = json.dumps({
        "choices": [{"finish_reason": finish_reason, "message": {"role": "assistant", "content": json.dumps(content)}}],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2,
                  "completion_tokens_details": {"reasoning_tokens": 0}},
    }).encode()
    response.url = prepared.url
    response.request = prepared
    return response


class OpenAINutritionEstimatorTest(TestCase):

    def setUp(self):
        super().setUp()
        self.requests = []

    def fake_send(self, content, finish_reason="stop"):
        def send(session, prepared, **kwargs):
            self.requests.append(prepared)
            return openai_response(prepared, content, finish_reason)
        return send

    @override_settings(OPENAI_API_KEY="sk-test")
    def test_estimate(self):
        from datagrowth.resources.storage.file_system import FileSystemStorage

        content = {"calories": 52, "carbs": 13.8, "fat": 0.2, "protein": 0.3}
        # No response cache during tests: every estimate makes the (faked) request
        with mock.patch.object(requests.Session, "send", self.fake_send(content)), \
                mock.patch.object(FileSystemStorage, "load", return_value=None), \
                mock.patch.object(FileSystemStorage, "save") as save:
            estimate = OpenAINutritionEstimator().estimate("Apple  ")
        save.assert_called_once()
        self.assertEqual(estimate, NutritionEstimate(**content))
        self.assertEqual(len(self.requests), 1)
        body = json.loads(self.requests[0].body)
        self.assertIn("Food: Apple\n", body["messages"][0]["content"])
        self.assertEqual(body["response_format"]["json_schema"]["name"], "NutritionEstimate")
        self.assertEqual(self.requests[0].headers["Authorization"], "Bearer sk-test")

    @override_settings(OPENAI_API_KEY="sk-test")
    def test_unfinished_answer(self):
        from datagrowth.resources.storage.file_system import FileSystemStorage

        with mock.patch.object(requests.Session, "send", self.fake_send({"calories": 1}, finish_reason="length")), \
                mock.patch.object(FileSystemStorage, "load", return_value=None), \
                mock.patch.object(FileSystemStorage, "save"):
            with self.assertRaises(NutritionEstimateError):
                OpenAINutritionEstimator().estimate("Apple")

    def test_empty_title(self):
        with self.assertRaises(NutritionEstimateError):
            OpenAINutritionEstimator().estimate("  ")


@override_settings(NUTRITION_ESTIMATOR="none")
class FoodViewsTest(TestCase):

    def setUp(self):
        super().setUp()
        self.user = get_user_model().objects.create_user("eater", password="secret-pass-123")
        self.client.force_login(self.user)

    def test_index_and_search(self):
        FoodItem.objects.create(title="Banana")
        FoodItem.objects.create(title="Bread")
        response = self.client.get("/foods/")
        self.assertContains(response, "Banana")
        response = self.client.get("/foods/?q=ban", headers={"HX-Request": "true", "HX-Target": "food-results"})
        self.assertContains(response, "Banana")
        self.assertNotContains(response, "Bread")
        self.assertNotContains(response, "<header")
        response = self.client.get("/foods/?q=zzz", headers={"HX-Request": "true", "HX-Target": "food-results"})
        self.assertContains(response, "/foods/new/?title=zzz")

    def test_create_and_edit(self):
        response = self.client.post("/foods/new/", food_form_data(title="Apple"), headers={"HX-Request": "true"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response["HX-Location"])["path"], "/foods/apple/")
        response = self.client.get("/foods/apple/")
        self.assertContains(response, 'value="52.0"')
        response = self.client.post("/foods/apple/", food_form_data(title="Green apple", calories=50),
                                    headers={"HX-Request": "true", "HX-Boosted": "true"})
        self.assertEqual(json.loads(response["HX-Trigger"])["toast"], "Saved")
        self.assertEqual(response["HX-Replace-Url"], "/foods/apple/")  # saving adds no history entry
        item = FoodItem.objects.get(slug="apple")
        self.assertEqual(item.title, "Green apple")
        self.assertAlmostEqual(item.calories, 0.5)

    def test_verify_button(self):
        response = self.client.post("/foods/new/", food_form_data(title="Bare", calories=None, carbs=None, fat=None,
                                                                   protein=None))
        item = FoodItem.objects.get(slug="bare")
        response = self.client.get("/foods/bare/")
        self.assertRegex(response.content.decode(), r'value="verify" data-verify-button[^>]*\s+disabled>')
        self.assertContains(response, "Not verified yet")
        response = self.client.post("/foods/bare/", food_form_data(title="Bare", action="verify"))
        self.assertEqual(json.loads(response["HX-Trigger"])["toast"], "Verified")
        self.assertContains(response, "Verified ")
        item.refresh_from_db()
        self.assertEqual(item.verified_by, self.user)
        results = self.client.get("/foods/?q=bare", headers={"HX-Request": "true", "HX-Target": "food-results"})
        self.assertContains(results, 'aria-label="Verified"')
        # Verifying with a missing value is refused
        response = self.client.post("/foods/bare/", food_form_data(title="Bare", fat=None, action="verify"))
        self.assertContains(response, "Needed to verify")

    def test_listing_leaves_out_missing_macros(self):
        FoodItem.objects.create(title="Half known", calories=1.2, carbs=0.3)
        results = self.client.get("/foods/?q=half", headers={"HX-Request": "true", "HX-Target": "food-results"})
        content = " ".join(results.content.decode().split())
        self.assertIn("120 kcal</span> · C 30", content)
        self.assertNotIn("· F", content)
        self.assertNotIn("· P", content)

    def test_estimate_view(self):
        with mock.patch("foods.views.get_nutrition_estimator", return_value=FakeEstimator()):
            response = self.client.post("/foods/estimate/", {"title": "Banana"})
            self.assertContains(response, 'value="89.0"')
            self.assertContains(response, "Estimated by Fake")
            response = self.client.post("/foods/estimate/", {"title": ""})
            self.assertContains(response, "Give the food a name first.")
            self.assertNotContains(response, "This field is required")

    def test_delete(self):
        item = FoodItem.objects.create(title="Apple")
        FoodLog.objects.create(user=self.user, day="2026-11-28", section="lunch", food_item=item)
        response = self.client.get("/foods/apple/delete/")
        self.assertContains(response, "so it can't be deleted")
        response = self.client.post("/foods/apple/delete/")
        self.assertTrue(FoodItem.objects.filter(pk=item.pk).exists())
        FoodLog.objects.all().delete()
        response = self.client.post("/foods/apple/delete/", headers={"HX-Request": "true"})
        self.assertFalse(FoodItem.objects.filter(pk=item.pk).exists())
        self.assertTrue(json.loads(response["HX-Trigger"])["closeSheet"])

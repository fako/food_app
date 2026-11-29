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


def food_form_data(title="Apple", calories=52, carbs=13.8, fat=0.2, protein=0.3, estimated=""):
    return {
        "title": title,
        "calories_per_100g": calories,
        "carbs_per_100g": carbs,
        "fat_per_100g": fat,
        "protein_per_100g": protein,
        "estimated": estimated,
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
        self.assertFalse(item.is_estimated)

    def test_shows_per_100g(self):
        item = FoodItem.objects.create(title="Apple", calories=0.52, carbs=0.138)
        form = FoodItemForm(instance=item)
        self.assertEqual(form.initial["calories_per_100g"], 52.0)

    def test_estimated_flag(self):
        item = FoodItemForm(food_form_data(estimated="True")).save()
        self.assertTrue(item.is_estimated)
        # Saving without changes keeps it an estimate, even though the form rounds to one decimal
        item.calories = 0.52345
        item.save()
        form = FoodItemForm(food_form_data(calories=52.3), instance=item)
        self.assertTrue(form.is_valid())
        self.assertTrue(form.save().is_estimated)
        item.refresh_from_db()
        self.assertAlmostEqual(item.calories, 0.52345)
        # Correcting a value makes it a checked value
        form = FoodItemForm(food_form_data(calories=60), instance=item)
        self.assertTrue(form.is_valid())
        self.assertFalse(form.save().is_estimated)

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
        response = self.client.post("/foods/apple/", food_form_data(title="Green apple", calories=50))
        self.assertEqual(json.loads(response["HX-Trigger"])["toast"], "Saved")
        item = FoodItem.objects.get(slug="apple")
        self.assertEqual(item.title, "Green apple")
        self.assertAlmostEqual(item.calories, 0.5)

    def test_estimate_view(self):
        with mock.patch("foods.views.get_nutrition_estimator", return_value=FakeEstimator()):
            response = self.client.post("/foods/estimate/", {"title": "Banana"})
            self.assertContains(response, 'value="89.0"')
            self.assertContains(response, 'name="estimated" value="True"')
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

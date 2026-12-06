import json
from unittest import mock

import requests
from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from diary.models import FoodLog
from foods.forms import FoodItemForm
from foods.models import FoodItem
from foods import autofill
from foods.nutrients import Nutrients
from foods.nutrition import (AnthropicNutritionEstimator, NoNutritionEstimator, NutritionEstimate,
                             NutritionEstimateError, OpenAINutritionEstimator, get_nutrition_estimator)
from foods.tasks import fill_missing_nutrition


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

    def estimate(self, title: str, known: Nutrients | None = None) -> NutritionEstimate:
        if not title:
            raise NutritionEstimateError("Give the food a name first.")
        return NutritionEstimate(calories=89, carbs=22.8, fat=0.3, protein=1.1)


class FoodItemModelTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user("owner")

    def test_search_ranks_prefix_first(self):
        FoodItem.objects.create(owner=self.owner, title="Pineapple")
        FoodItem.objects.create(owner=self.owner, title="Apple pie")
        FoodItem.objects.create(owner=self.owner, title="Apple")
        self.assertEqual([item.title for item in FoodItem.objects.owned_by(self.owner).search("apple")],
                         ["Apple", "Apple pie", "Pineapple"])
        foods = FoodItem.objects.owned_by(self.owner)
        self.assertEqual([item.title for item in foods.search("pie apple")], ["Apple pie"])

    def test_title_starts_with_capital(self):
        self.assertEqual(FoodItem.objects.create(owner=self.owner, title="  greek  yoghurt ").title, "Greek yoghurt")
        self.assertEqual(FoodItem.objects.create(owner=self.owner, title="iJsbergsla").title, "IJsbergsla")
        form = FoodItemForm(food_form_data(title="banana"), owner=self.owner)
        self.assertTrue(form.is_valid())
        self.assertEqual(form.save().title, "Banana")

    def test_nutrients(self):
        item = FoodItem(title="Rice", calories=1.3, carbs=0.28, fat=0.003, protein=0.027)
        self.assertAlmostEqual(item.nutrients(150).calories, 195)
        self.assertAlmostEqual(item.per_100g.carbs, 28)


class FoodItemFormTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user("owner")

    def test_stores_per_gram(self):
        form = FoodItemForm(food_form_data(), owner=self.owner)
        self.assertTrue(form.is_valid(), form.errors)
        item = form.save()
        self.assertAlmostEqual(item.calories, 0.52)
        self.assertAlmostEqual(item.carbs, 0.138)
        self.assertFalse(item.is_verified)

    def test_shows_per_100g(self):
        item = FoodItem.objects.create(owner=self.owner, title="Apple", calories=0.52, carbs=0.138)
        form = FoodItemForm(instance=item)
        self.assertEqual(form.initial["calories_per_100g"], 52.0)

    def test_values_are_optional(self):
        form = FoodItemForm(food_form_data(title="Mystery stew", calories=None, carbs=None, fat=None, protein=None),
                            owner=self.owner)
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
        form = FoodItemForm(food_form_data(protein=None), verify=True, owner=self.owner)
        self.assertFalse(form.is_valid())
        self.assertEqual(form.errors["protein_per_100g"], ["Needed to verify"])

    def test_verification(self):
        user = get_user_model().objects.create_user("checker")
        item = FoodItemForm(food_form_data(), verify=True, owner=self.owner).save(user=user)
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

    def test_default_quantity(self):
        item = FoodItemForm(food_form_data(), owner=self.owner).save()
        self.assertEqual(item.default_quantity, 100)
        self.assertEqual(FoodItemForm().initial["default_quantity"], "100")
        item = FoodItemForm(food_form_data(default_quantity="12.5"), instance=item).save()
        self.assertEqual(item.default_quantity, 12.5)
        self.assertEqual(FoodItemForm(instance=item).initial["default_quantity"], "12.5")
        self.assertEqual(item.default_grams, 12)
        # Left out of the form data keeps the quantity, an empty field means the usual 100
        self.assertEqual(FoodItemForm(food_form_data(), instance=item).save().default_quantity, 12.5)
        self.assertEqual(FoodItemForm(food_form_data(default_quantity=""), instance=item).save().default_quantity, 100)
        for invalid in ("0", "-5", "20000", "lots"):
            form = FoodItemForm(food_form_data(default_quantity=invalid), owner=self.owner)
            self.assertFalse(form.is_valid())
            self.assertIn("default_quantity", form.errors)

    def test_default_quantity_and_verification(self):
        # Verifying does not need a quantity, and changing the quantity keeps the verification
        item = FoodItemForm(food_form_data(default_quantity=""), verify=True, owner=self.owner).save()
        self.assertTrue(item.is_verified)
        item = FoodItemForm(food_form_data(default_quantity=60), instance=item).save()
        self.assertEqual(item.default_quantity, 60)
        self.assertTrue(item.is_verified)
        # And it does not count as a change that lets the background fill try again
        item.estimation_attempted_at = timezone.now()
        item.save()
        item = FoodItemForm(food_form_data(default_quantity=30), instance=item).save()
        self.assertIsNotNone(item.estimation_attempted_at)

    def test_validation(self):
        form = FoodItemForm(food_form_data(calories=-1), owner=self.owner)
        self.assertFalse(form.is_valid())
        self.assertIn("calories_per_100g", form.errors)


class EstimatorSelectionTest(TestCase):

    @override_settings(NUTRITION_ESTIMATOR="openai", OPENAI_API_KEY=None)
    def test_unavailable_falls_back(self):
        self.assertIsInstance(get_nutrition_estimator(), NoNutritionEstimator)

    @override_settings(NUTRITION_ESTIMATOR="openai", OPENAI_API_KEY="sk-test")
    def test_openai(self):
        self.assertIsInstance(get_nutrition_estimator(), OpenAINutritionEstimator)

    @override_settings(NUTRITION_ESTIMATOR="anthropic", ANTHROPIC_API_KEY="sk-ant-test")
    def test_anthropic(self):
        self.assertIsInstance(get_nutrition_estimator(), AnthropicNutritionEstimator)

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


def anthropic_response(prepared: requests.PreparedRequest, content: dict, stop_reason: str = "end_turn"):
    response = requests.Response()
    response.status_code = 200
    response.headers["Content-Type"] = "application/json"
    response._content = json.dumps({
        "type": "message", "role": "assistant", "model": "claude-haiku-5-5", "stop_reason": stop_reason,
        "content": [{"type": "thinking", "thinking": "", "signature": "x"},
                    {"type": "text", "text": json.dumps(content)}],
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }).encode()
    response.url = prepared.url
    response.request = prepared
    return response


@override_settings(ANTHROPIC_API_KEY="sk-ant-test")
class AnthropicNutritionEstimatorTest(TestCase):

    def setUp(self):
        super().setUp()
        from datagrowth.resources.storage.file_system import FileSystemStorage
        self.requests = []
        # No response cache during tests: every estimate makes the (faked) request
        for patcher in [mock.patch.object(FileSystemStorage, "load", return_value=None),
                        mock.patch.object(FileSystemStorage, "save")]:
            patcher.start()
            self.addCleanup(patcher.stop)

    def estimate(self, content, stop_reason="end_turn", **kwargs):
        def send(session, prepared, **send_kwargs):
            self.requests.append(prepared)
            return anthropic_response(prepared, content, stop_reason)
        with mock.patch.object(requests.Session, "send", send):
            return AnthropicNutritionEstimator().estimate(**kwargs)

    def test_estimate(self):
        content = {"calories": 52, "carbs": 13.8, "fat": 0.2, "protein": 0.3}
        known = Nutrients(calories=0.52, carbs=None, fat=0.0, protein=None).scale(100)
        estimate = self.estimate(content, title="Apple  ", known=known)
        self.assertEqual(estimate, NutritionEstimate(**content))
        self.assertEqual(len(self.requests), 1)
        request = self.requests[0]
        self.assertEqual(request.url, "https://api.anthropic.com/v1/messages")
        self.assertEqual(request.headers["x-api-key"], "sk-ant-test")
        body = json.loads(request.body)
        self.assertEqual(body["model"], "claude-haiku-5-5")
        self.assertEqual(body["max_tokens"], 4096)
        self.assertEqual(body["output_config"]["effort"], "low")
        schema = body["output_config"]["format"]["schema"]
        self.assertFalse(schema["additionalProperties"])
        self.assertNotIn("minimum", json.dumps(schema))  # Anthropic refuses numeric bounds
        prompt = body["messages"][0]["content"]
        self.assertIn("per 100 gram", prompt)
        self.assertIn("- Calories: 52 kcal\n- Fat: 0 g\n", prompt)
        self.assertTrue(prompt.endswith("Food: Apple"))

    def test_key_stays_out_of_storage(self):
        from datagrowth.resources.storage.file_system import FileSystemStorage

        self.estimate({"calories": 52, "carbs": 13.8, "fat": 0.2, "protein": 0.3}, title="Apple")
        self.assertEqual(self.requests[0].headers["x-api-key"], "sk-ant-test")
        stored = FileSystemStorage.save.call_args.args[0]
        self.assertNotIn("sk-ant-test", stored.model_dump_json())

    def test_without_known_values(self):
        self.estimate({"calories": 52, "carbs": 13.8, "fat": 0.2, "protein": 0.3}, title="Apple")
        self.assertNotIn("already known", json.loads(self.requests[0].body)["messages"][0]["content"])

    def test_refusal(self):
        with self.assertRaises(NutritionEstimateError):
            self.estimate({}, stop_reason="refusal", title="Apple")

    def test_impossible_values(self):
        with self.assertRaises(NutritionEstimateError):
            self.estimate({"calories": -5, "carbs": 13.8, "fat": 0.2, "protein": 0.3}, title="Apple")


class FailingEstimator(FakeEstimator):

    def estimate(self, title: str, known: Nutrients | None = None) -> NutritionEstimate:
        raise NutritionEstimateError("No answer")


class AutofillTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user("owner")

    def test_fills_only_missing_values(self):
        user = get_user_model().objects.create_user("checker")
        # Verified with a missing value: possible through the admin
        banana = FoodItem.objects.create(owner=self.owner, title="Banana", calories=0.9,
                                         verified_at="2026-11-01T00:00Z",
                                         verified_by=user)
        complete = FoodItem.objects.create(owner=self.owner, title="Apple", calories=0.52, carbs=0.138, fat=0.002,
                                           protein=0.003)
        report = autofill.fill_missing_nutrition(estimator=FakeEstimator())
        self.assertEqual(report.filled, ["Banana"])
        banana.refresh_from_db()
        self.assertAlmostEqual(banana.calories, 0.9)  # the value a person entered stays
        self.assertAlmostEqual(banana.carbs, 0.228)
        self.assertAlmostEqual(banana.fat, 0.003)
        self.assertAlmostEqual(banana.protein, 0.011)
        self.assertFalse(banana.is_verified)
        self.assertIsNone(banana.verified_by)
        self.assertIsNotNone(banana.estimation_attempted_at)
        complete.refresh_from_db()
        self.assertIsNone(complete.estimation_attempted_at)

    def test_only_zeros_count_as_missing(self):
        placeholder = FoodItem.objects.create(owner=self.owner, title="Onion", calories=0, carbs=0, fat=0, protein=None)
        water = FoodItem.objects.create(owner=self.owner, title="Water", calories=0, carbs=0, fat=0, protein=0,
                                        verified_at="2026-11-01T00:00Z")
        oil = FoodItem.objects.create(owner=self.owner, title="Olive oil", calories=8.84, carbs=0, fat=None, protein=0)
        estimator = FakeEstimator()
        with mock.patch.object(estimator, "estimate", wraps=estimator.estimate) as estimate:
            report = autofill.fill_missing_nutrition(estimator=estimator)
        self.assertEqual(sorted(report.filled), ["Olive oil", "Onion"])
        known = {call.args[0]: call.kwargs["known"] for call in estimate.call_args_list}
        self.assertTrue(known["Onion"].is_empty)  # zeros that get replaced are not passed on as known
        self.assertEqual(known["Olive oil"], Nutrients(calories=884, carbs=0, fat=None, protein=0))
        placeholder.refresh_from_db()
        self.assertAlmostEqual(placeholder.calories, 0.89)
        self.assertAlmostEqual(placeholder.protein, 0.011)
        oil.refresh_from_db()
        self.assertEqual((oil.carbs, oil.protein), (0, 0))  # zeros of a food that has values are real
        self.assertAlmostEqual(oil.fat, 0.003)
        water.refresh_from_db()
        self.assertIsNone(water.estimation_attempted_at)  # verified zeros stay

    def test_editing_values_allows_a_new_attempt(self):
        food_item = FoodItem.objects.create(owner=self.owner, title="Onion",
                                            estimation_attempted_at="2026-11-30T10:00Z")
        form = FoodItemForm(food_form_data("Onion", calories=None, carbs=None, fat=None, protein=None),
                            instance=food_item)
        form.save()
        food_item.refresh_from_db()
        self.assertIsNotNone(food_item.estimation_attempted_at)  # nothing changed
        form = FoodItemForm(food_form_data("Onion", calories=40, carbs=None, fat=None, protein=None),
                            instance=food_item)
        form.save()
        food_item.refresh_from_db()
        self.assertIsNone(food_item.estimation_attempted_at)

    def test_failures_wait_before_retrying(self):
        food_item = FoodItem.objects.create(owner=self.owner, title="Mystery")
        report = autofill.fill_missing_nutrition(estimator=FailingEstimator())
        self.assertEqual(report.failed, ["Mystery"])
        # Asked about just now, so the next run leaves it alone
        self.assertEqual(str(autofill.fill_missing_nutrition(estimator=FakeEstimator())), "filled 0, failed 0")
        FoodItem.objects.filter(pk=food_item.pk).update(estimation_attempted_at="2026-01-01T00:00Z")
        self.assertEqual(autofill.fill_missing_nutrition(estimator=FakeEstimator()).filled, ["Mystery"])

    def test_limit_and_order(self):
        for title in ["One", "Two", "Three"]:
            FoodItem.objects.create(owner=self.owner, title=title)
        self.assertEqual(autofill.fill_missing_nutrition(limit=2, estimator=FakeEstimator()).filled, ["One", "Two"])
        self.assertEqual(autofill.fill_missing_nutrition(limit=2, estimator=FakeEstimator()).filled, ["Three"])

    def test_claimed_food_is_skipped(self):
        food_item = FoodItem.objects.create(owner=self.owner, title="Pear")
        self.assertTrue(autofill.claim(food_item))
        self.assertFalse(autofill.claim(food_item))  # another run already asked about it

    def test_deleted_while_estimating(self):
        food_item = FoodItem.objects.create(owner=self.owner, title="Pear")
        FoodItem.objects.filter(pk=food_item.pk).delete()
        self.assertEqual(autofill.fill_food_item(food_item, FakeEstimator()), [])

    @override_settings(NUTRITION_ESTIMATOR="anthropic", ANTHROPIC_API_KEY=None)
    def test_task_without_key(self):
        FoodItem.objects.create(owner=self.owner, title="Pear")
        self.assertEqual(fill_missing_nutrition(), "filled 0, failed 0")
        self.assertIsNone(FoodItem.objects.get().estimation_attempted_at)

    @override_settings(NUTRITION_ESTIMATOR="anthropic", ANTHROPIC_API_KEY="sk-ant-test")
    def test_task(self):
        FoodItem.objects.create(owner=self.owner, title="Pear")
        with mock.patch.object(AnthropicNutritionEstimator, "estimate",
                               return_value=NutritionEstimate(calories=57, carbs=15.2, fat=0.1, protein=0.4)) as estimate:
            self.assertEqual(fill_missing_nutrition(), "filled 1, failed 0")
        estimate.assert_called_once()
        self.assertEqual(estimate.call_args.args, ("Pear",))
        self.assertAlmostEqual(FoodItem.objects.get().calories, 0.57)


@override_settings(NUTRITION_ESTIMATOR="none")
class FoodViewsTest(TestCase):

    def setUp(self):
        super().setUp()
        self.user = get_user_model().objects.create_user("eater", password="secret-pass-123")
        self.owner = self.user
        self.client.force_login(self.user)

    def test_index_and_search(self):
        FoodItem.objects.create(owner=self.owner, title="Banana")
        FoodItem.objects.create(owner=self.owner, title="Bread")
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

    def test_estimated_label(self):
        FoodItem.objects.create(owner=self.owner, title="Pear", calories=0.57, carbs=0.152, fat=0.001, protein=0.004)
        self.assertNotContains(self.client.get("/foods/new/"), "Estimated")
        self.assertContains(self.client.get("/foods/pear/"), "Estimated")
        response = self.client.post("/foods/pear/", food_form_data(title="Pear", calories=57, carbs=15.2, fat=0.1,
                                                                   protein=0.4, action="verify"))
        self.assertNotContains(response, "Estimated")
        self.assertNotContains(self.client.get("/foods/pear/"), "Estimated")
        # Emptied, or only zeros: nothing is estimated (yet)
        response = self.client.post("/foods/pear/", food_form_data(title="Pear", calories=None, carbs=None, fat=None,
                                                                   protein=None))
        self.assertNotContains(response, "Estimated")
        response = self.client.post("/foods/pear/", food_form_data(title="Pear", calories=0, carbs=0, fat=0,
                                                                   protein=0))
        self.assertNotContains(response, "Estimated")
        response = self.client.post("/foods/pear/", food_form_data(title="Pear", calories=57, carbs=None, fat=None,
                                                                   protein=None))
        self.assertContains(response, "Estimated")

    def test_listing_leaves_out_missing_macros(self):
        FoodItem.objects.create(owner=self.owner, title="Half known", calories=1.2, carbs=0.3)
        results = self.client.get("/foods/?q=half", headers={"HX-Request": "true", "HX-Target": "food-results"})
        content = " ".join(results.content.decode().split())
        self.assertIn("120 kcal</span> · C 30", content)
        self.assertNotIn("· F", content)
        self.assertNotIn("· P", content)

    def test_delete(self):
        item = FoodItem.objects.create(owner=self.owner, title="Apple")
        FoodLog.objects.create(user=self.user, day="2026-11-28", section="lunch", food_item=item)
        response = self.client.get("/foods/apple/delete/")
        self.assertContains(response, "so it can't be deleted")
        response = self.client.post("/foods/apple/delete/")
        self.assertTrue(FoodItem.objects.filter(pk=item.pk).exists())
        FoodLog.objects.all().delete()
        response = self.client.post("/foods/apple/delete/", headers={"HX-Request": "true"})
        self.assertFalse(FoodItem.objects.filter(pk=item.pk).exists())
        self.assertTrue(json.loads(response["HX-Trigger"])["closeSheet"])

    def test_other_users_foods_are_not_reachable(self):
        other = get_user_model().objects.create_user("other")
        pear = FoodItem.objects.create(owner=other, title="Pear")
        self.assertNotContains(self.client.get("/foods/"), "Pear")
        for url in ("/foods/pear/", "/foods/pear/delete/"):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertEqual(self.client.post("/foods/pear/", food_form_data(title="Mine now")).status_code, 404)
        self.assertEqual(self.client.post("/foods/pear/delete/").status_code, 404)
        pear.refresh_from_db()
        self.assertEqual(pear.title, "Pear")
        # My own pear gets the same slug and belongs to me
        self.client.post("/foods/new/", food_form_data(title="Pear"), headers={"HX-Request": "true"})
        mine = FoodItem.objects.get(owner=self.user)
        self.assertEqual(mine.slug, "pear")
        self.assertContains(self.client.get("/foods/pear/"), f'value="{mine.title}"')


class OwnerMigrationTest(TransactionTestCase):
    """
    Foods and recipes from before ownership go to the first superuser.
    """
    before = [("foods", "0005_default_quantity"), ("recipes", "0001_initial")]
    after = [("foods", "0007_owner_required"), ("recipes", "0003_owner_required")]

    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def tearDown(self):
        self.migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())
        super().tearDown()

    def test_first_superuser_owns_everything(self):
        apps = self.migrate(self.before)
        User = apps.get_model("auth", "User")
        User.objects.create(username="eater")
        User.objects.create(username="second-admin", is_superuser=True)
        admin = User.objects.create(username="admin", is_superuser=True)
        User.objects.filter(pk=admin.pk).update(id=0)  # the first superuser, by id, was created last
        apple = apps.get_model("foods", "FoodItem").objects.create(title="Apple", slug="apple")
        apps.get_model("recipes", "Recipe").objects.create(title="Apple snack", slug="apple-snack")

        apps = self.migrate(self.after)
        food_item = apps.get_model("foods", "FoodItem").objects.get(pk=apple.pk)
        recipe = apps.get_model("recipes", "Recipe").objects.get()
        self.assertEqual(food_item.owner.username, "admin")
        self.assertEqual(recipe.owner.username, "admin")

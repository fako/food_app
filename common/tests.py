from datetime import date

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.test import SimpleTestCase, TestCase

from common.dates import month_grid, ordinal, shift_month, short_day_label
from common.jinja2 import number
from common.slugs import unique_slug
from foods.models import FoodItem
from recipes.models import Recipe


class DateHelpersTest(SimpleTestCase):

    def test_ordinal(self):
        self.assertEqual(
            [ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 31, 111)],
            ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "23rd", "31st", "111th"],
        )

    def test_short_day_label(self):
        reference = date(2026, 11, 28)
        self.assertEqual(short_day_label(date(2026, 11, 28), reference), "Today")
        self.assertEqual(short_day_label(date(2026, 11, 27), reference), "Yesterday")
        self.assertEqual(short_day_label(date(2026, 11, 29), reference), "Tomorrow")
        self.assertEqual(short_day_label(date(2026, 11, 2), reference), "Mon 2nd")
        self.assertEqual(short_day_label(date(2026, 12, 1), reference), "Tue 1st Dec")
        self.assertEqual(short_day_label(date(2025, 11, 22), reference), "Sat 22nd Nov 2025")

    def test_month_grid(self):
        weeks = month_grid(2026, 11)  # November 2026 starts on a Sunday
        self.assertEqual(weeks[0][0], date(2026, 10, 26))
        self.assertEqual(weeks[0][-1], date(2026, 11, 1))
        self.assertEqual(weeks[-1][-1], date(2026, 12, 6))
        self.assertTrue(all(len(week) == 7 for week in weeks))

    def test_shift_month(self):
        self.assertEqual(shift_month(2026, 1, -1), (2025, 12))
        self.assertEqual(shift_month(2026, 12, 1), (2027, 1))

    def test_number(self):
        self.assertEqual(number(1234.4), "1,234")
        self.assertEqual(number(12.0, 1), "12")
        self.assertEqual(number(12.25, 1), "12.2")
        self.assertEqual(number(-0.2), "0")
        self.assertEqual(number(None), "")


class AppIconTest(SimpleTestCase):

    def test_manifest_is_public_and_points_to_icons(self):
        response = self.client.get("/manifest.webmanifest")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/manifest+json")
        manifest = response.json()
        self.assertEqual(manifest["start_url"], "/diary/")
        purposes = {icon["purpose"] for icon in manifest["icons"]}
        self.assertEqual(purposes, {"any", "maskable"})
        for icon in manifest["icons"]:
            self.assertTrue(finders.find(icon["src"].removeprefix("/static/")), icon["src"])

    def test_favicon_redirects_to_static_file(self):
        response = self.client.get("/favicon.ico")
        self.assertRedirects(response, "/static/icons/favicon.ico", fetch_redirect_response=False)


class AppVersionTest(SimpleTestCase):

    def test_version_is_public_and_never_cached(self):
        response = self.client.get("/version/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"version": settings.APP_VERSION})
        self.assertIn("no-store", response["Cache-Control"])

    def test_responses_and_pages_carry_the_version(self):
        response = self.client.get("/login/")
        self.assertEqual(response["X-App-Version"], settings.APP_VERSION)
        self.assertContains(response, f'version: "{settings.APP_VERSION}"')


class SlugTest(TestCase):

    def test_unique_and_reserved(self):
        owner = get_user_model().objects.create_user("owner")
        self.assertEqual(unique_slug(FoodItem, "New", reserved=("new",)), "new-2")
        FoodItem.objects.create(owner=owner, title="Apple")
        self.assertEqual(FoodItem.objects.create(owner=owner, title="Apple").slug, "apple-2")
        self.assertEqual(FoodItem.objects.create(owner=owner, title="New").slug, "new-2")

    def test_unique_per_owner(self):
        owner, other = (get_user_model().objects.create_user(name) for name in ("owner", "other"))
        FoodItem.objects.create(owner=owner, title="Apple")
        self.assertEqual(FoodItem.objects.create(owner=other, title="Apple").slug, "apple")
        self.assertEqual(Recipe.objects.create(owner=owner, title="Porridge").slug, "porridge")
        self.assertEqual(Recipe.objects.create(owner=other, title="Porridge").slug, "porridge")
        self.assertEqual(Recipe.objects.create(owner=other, title="Porridge").slug, "porridge-2")


class AuthTest(TestCase):

    def test_pages_require_login(self):
        for url in ["/diary/", "/weight/", "/foods/", "/recipes/"]:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertTrue(response["Location"].startswith("/login/?next="), url)

    def test_login_and_logout(self):
        get_user_model().objects.create_user("eater", password="secret-pass-123")
        response = self.client.get("/login/")
        self.assertContains(response, "Sign in")
        response = self.client.post("/login/", {"username": "eater", "password": "secret-pass-123",
                                                "next": "https://evil.example.com/"})
        self.assertRedirects(response, "/diary/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/diary/").status_code, 200)
        self.client.post("/logout/")
        self.assertEqual(self.client.get("/diary/").status_code, 302)

    def test_boosted_navigation_gets_fragment(self):
        get_user_model().objects.create_user("eater", password="secret-pass-123")
        self.client.login(username="eater", password="secret-pass-123")
        full = self.client.get("/foods/")
        self.assertContains(full, "<!doctype html>")
        fragment = self.client.get("/foods/", headers={"HX-Request": "true", "HX-Boosted": "true"})
        self.assertNotContains(fragment, "<!doctype html>")
        self.assertContains(fragment, "<title>Foods · Food App</title>")

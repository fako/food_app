import json
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from common.dates import today
from weights.charts import build_chart, daily_series, get_period, weekly_series
from weights.models import WeightLog


END = date(2026, 11, 28)


class SeriesTest(SimpleTestCase):

    def test_daily_fills_gaps_with_last_known(self):
        logs = {date(2026, 11, 24): 80.0, date(2026, 11, 27): 79.0}
        points = daily_series(logs, date(2026, 11, 22), END, last_known=None)
        self.assertEqual([point.value for point in points], [None, None, 80.0, 80.0, 80.0, 79.0, 79.0])
        self.assertEqual([point.is_measured for point in points], [False, False, True, False, False, True, False])

    def test_daily_starts_from_history(self):
        points = daily_series({}, date(2026, 11, 26), END, last_known=81.5)
        self.assertEqual([point.value for point in points], [81.5, 81.5, 81.5])

    def test_weekly_averages_end_on_last_day(self):
        logs = {END - timedelta(days=index): 80.0 + index for index in range(14)}
        daily = daily_series(logs, END - timedelta(days=15), END, last_known=None)
        weeks = weekly_series(daily)
        self.assertEqual(len(weeks), 3)
        self.assertEqual(weeks[-1].end, END)
        self.assertEqual(weeks[-1].start, END - timedelta(days=6))
        self.assertAlmostEqual(weeks[-1].value, 83.0)  # average of 80..86
        self.assertAlmostEqual(weeks[-2].value, 90.0)  # average of 87..93
        self.assertIsNone(weeks[0].value)  # two days before the first log


class ChartTest(SimpleTestCase):

    def test_no_history(self):
        self.assertIsNone(build_chart({}, None, get_period("30d"), END))

    def test_only_old_history_extrapolates(self):
        chart = build_chart({}, Decimal("82.3"), get_period("7d"), END)
        self.assertEqual(len(chart.points), 7)
        self.assertTrue(all(point.value == 82.3 for point in chart.points))
        self.assertEqual(chart.change, 0)
        self.assertEqual(chart.latest, 82.3)
        self.assertEqual(chart.x_ticks[-1][1], "Sat")

    def test_daily_and_weekly(self):
        logs = {END - timedelta(days=index): Decimal(80) + Decimal(index) / 10 for index in range(0, 365, 3)}
        daily = build_chart(logs, None, get_period("30d"), END)
        self.assertFalse(daily.is_weekly)
        self.assertEqual(len(daily.points), 28)  # the first log in the period is on the third day
        weekly = build_chart(logs, None, get_period("1y"), END)
        self.assertTrue(weekly.is_weekly)
        self.assertEqual(len(weekly.points), 52)  # 53 weeks, but the one day first week is before any log
        self.assertLess(weekly.change, 0)
        for chart in (daily, weekly):
            for point in chart.points:
                self.assertTrue(chart.left <= point.x <= chart.plot_right)
                self.assertTrue(chart.top <= point.y <= chart.plot_bottom)

    def test_unknown_period(self):
        self.assertEqual(get_period("forever").key, "30d")


class WeightViewsTest(TestCase):

    def setUp(self):
        super().setUp()
        self.user = get_user_model().objects.create_user("eater", password="secret-pass-123")
        self.client.force_login(self.user)

    def test_index(self):
        response = self.client.get("/weight/")
        self.assertContains(response, "No weight logged yet")
        for index in range(12):
            WeightLog.objects.create(user=self.user, day=today() - timedelta(days=index * 2), weight=80 + index)
        response = self.client.get("/weight/?period=90d")
        self.assertContains(response, "<svg")
        self.assertContains(response, "weekly average")
        self.assertEqual(response.content.decode().count("kg</span>\n"), 10)  # the last 10 logs

    def test_add_replaces_same_day(self):
        response = self.client.get("/weight/add/", headers={"HX-Request": "true"})
        self.assertContains(response, "Log weight")
        data = {"day": today().isoformat(), "weight": "81.4", "period": "7d"}
        response = self.client.post("/weight/add/", data, headers={"HX-Request": "true"})
        self.assertEqual(json.loads(response["HX-Location"])["path"], "/weight/?period=7d")
        self.client.post("/weight/add/", {**data, "weight": "81.1"}, headers={"HX-Request": "true"})
        self.assertEqual(WeightLog.objects.get(user=self.user).weight, Decimal("81.1"))
        response = self.client.post("/weight/add/", {**data, "day": (today() + timedelta(days=1)).isoformat()})
        self.assertContains(response, "in the future")

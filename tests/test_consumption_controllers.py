"""Offline controller & route tests for Consumption & Monthly Reports (FR-15--18)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
import re
import unittest
from unittest.mock import patch

from smart_pantry import create_app
from smart_pantry.config import TestConfig
from smart_pantry.core import security
from smart_pantry.core.errors import InsufficientStockError, ValidationError
from smart_pantry.core.identifiers import new_uuid7
from smart_pantry.models.consumption import (
    ConsumptionDeduction,
    ConsumptionEvent,
    ConsumptionEventCounts,
    ConsumptionHistoryPage,
    IngredientConsumptionTotal,
    MonthlyConsumptionReport,
    RecipeCookFrequency,
)


_CSRF_RE = re.compile(r'name="csrf_token"\s+value="([^"]+)"')


def _extract_csrf(html: str) -> str:
    match = _CSRF_RE.search(html)
    if not match:
        raise AssertionError("Expected csrf_token hidden input in HTML")
    return match.group(1)


def _sample_event(*, event_id: int = 10, event_type: str = "cooking", corrected: bool = False):
    return ConsumptionEvent(
        event_id=event_id,
        user_id=new_uuid7(),
        recipe_id=7 if event_type == "cooking" else None,
        recipe_title="Tomato Soup" if event_type == "cooking" else None,
        event_type=event_type,
        servings_cooked=2 if event_type == "cooking" else None,
        consumed_at=datetime(2026, 12, 10, 18, 30, 0),
        corrected_at=datetime(2026, 12, 11, 9, 0, 0) if corrected else None,
        deductions=(
            ConsumptionDeduction(
                pantry_item_id=41,
                ingredient_id=5,
                ingredient_name="Tomatoes",
                unit_id=1,
                unit_symbol="g",
                quantity_deducted=Decimal("250.000000"),
            ),
        ),
    )


def _sample_choices():
    return {
        "recipes": [{"recipe_id": 7, "title": "Tomato Soup", "base_servings": 2}],
        "ingredients": [
            {"ingredient_id": 5, "name": "Tomatoes", "measurement_type": "mass", "default_unit_id": 1}
        ],
        "units": [{"unit_id": 1, "symbol": "g", "full_name": "gram", "measurement_type": "mass"}],
    }


class ConsumptionControllerTests(unittest.TestCase):
    def setUp(self):
        self.user_id = new_uuid7()
        self.user = security.AuthenticatedUser(
            user_id=self.user_id,
            full_name="Chef Member",
            normalized_email="chef@example.test",
            role="member",
            is_active=True,
            token_version=0,
        )
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": TestConfig.SECRET_KEY,
                "SESSION_COOKIE_SECURE": False,
            },
            user_loader=lambda uid: self.user if uid == self.user_id else None,
        )
        self.client = self.app.test_client()

    def _login(self) -> None:
        with self.app.app_context():
            token = security.create_access_token(
                self.user.user_id, self.user.role, self.user.token_version
            )
        self.client.set_cookie(self.app.config["JWT_COOKIE_NAME"], token)

    def test_requires_authentication_on_all_consumption_and_report_routes(self):
        for method, path in [
            ("GET", "/consumption"),
            ("POST", "/consumption/cooking"),
            ("POST", "/consumption/direct"),
            ("GET", "/consumption/10/edit"),
            ("POST", "/consumption/10/edit"),
            ("POST", "/consumption/10/delete"),
            ("GET", "/reports"),
        ]:
            resp = self.client.open(path, method=method)
            self.assertEqual(resp.status_code, 401, f"{method} {path}")
            json_resp = self.client.open(
                path, method=method, headers={"Accept": "application/json"}
            )
            self.assertEqual(json_resp.status_code, 401, f"JSON {method} {path}")

    def test_index_renders_history_and_json(self):
        self._login()
        history = ConsumptionHistoryPage(
            events=[_sample_event()],
            total=1,
            limit=20,
            offset=0,
        )
        with (
            patch(
                "smart_pantry.controllers.consumption.ConsumptionService.history_for_user",
                return_value=history,
            ) as mock_hist,
            patch(
                "smart_pantry.controllers.consumption.ConsumptionService.form_choices",
                return_value=_sample_choices(),
            ),
        ):
            html_resp = self.client.get("/consumption?event_type=cooking")
            self.assertEqual(html_resp.status_code, 200)
            html = html_resp.get_data(as_text=True)
            self.assertIn("Tomato Soup", html)
            self.assertIn("Tomatoes", html)
            self.assertIn("250 g", html)
            _extract_csrf(html)
            mock_hist.assert_called_once()

            json_resp = self.client.get(
                "/consumption?event_type=cooking",
                headers={"Accept": "application/json"},
            )
            self.assertEqual(json_resp.status_code, 200)
            payload = json_resp.get_json()
            self.assertEqual(payload["total"], 1)
            self.assertEqual(payload["events"][0]["recipe_title"], "Tomato Soup")
            self.assertEqual(payload["events"][0]["deductions"][0]["quantity_deducted"], "250")

    def test_record_cooking_html_csrf_and_json(self):
        self._login()
        event = _sample_event(event_id=22, event_type="cooking")
        with (
            patch(
                "smart_pantry.controllers.consumption.ConsumptionService.history_for_user",
                return_value=ConsumptionHistoryPage(events=[], total=0, limit=20, offset=0),
            ),
            patch(
                "smart_pantry.controllers.consumption.ConsumptionService.form_choices",
                return_value=_sample_choices(),
            ),
            patch(
                "smart_pantry.controllers.consumption.ConsumptionService.record_cooking",
                return_value=event,
            ) as mock_cook,
        ):
            csrf = _extract_csrf(self.client.get("/consumption").get_data(as_text=True))
            bad_csrf = self.client.post(
                "/consumption/cooking",
                data={"recipe_id": "7", "servings": "2"},
            )
            self.assertEqual(bad_csrf.status_code, 403)

            resp = self.client.post(
                "/consumption/cooking",
                data={
                    "csrf_token": csrf,
                    "recipe_id": "7",
                    "servings": "2",
                    "next": "recipe",
                },
            )
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/recipes/7", resp.headers["Location"])

            json_resp = self.client.post(
                "/consumption/cooking",
                json={"recipe_id": 7, "servings": 2},
                headers={"Accept": "application/json", "X-CSRF-Token": csrf},
            )
            self.assertEqual(json_resp.status_code, 201)
            self.assertEqual(json_resp.get_json()["event_id"], 22)
            self.assertEqual(mock_cook.call_count, 2)

    def test_record_direct_insufficient_stock_flashes_or_returns_conflict_json(self):
        self._login()
        with (
            patch(
                "smart_pantry.controllers.consumption.ConsumptionService.history_for_user",
                return_value=ConsumptionHistoryPage(events=[], total=0, limit=20, offset=0),
            ),
            patch(
                "smart_pantry.controllers.consumption.ConsumptionService.form_choices",
                return_value=_sample_choices(),
            ),
            patch(
                "smart_pantry.controllers.consumption.ConsumptionService.record_direct",
                side_effect=InsufficientStockError("Not enough Tomatoes in pantry."),
            ),
        ):
            csrf = _extract_csrf(self.client.get("/consumption").get_data(as_text=True))
            html_resp = self.client.post(
                "/consumption/direct",
                data={
                    "csrf_token": csrf,
                    "ingredient_id": "5",
                    "unit_id": "1",
                    "quantity": "999",
                },
            )
            self.assertEqual(html_resp.status_code, 302)
            self.assertTrue(html_resp.headers["Location"].endswith("/consumption"))

            json_resp = self.client.post(
                "/consumption/direct",
                json={"ingredient_id": 5, "unit_id": 1, "quantity": "999"},
                headers={"Accept": "application/json", "X-CSRF-Token": csrf},
            )
            self.assertEqual(json_resp.status_code, 409)

    def test_edit_correct_and_delete_event(self):
        self._login()
        original = _sample_event(event_id=10, event_type="direct", corrected=False)
        corrected = _sample_event(event_id=10, event_type="direct", corrected=True)
        with (
            patch(
                "smart_pantry.controllers.consumption.ConsumptionService.get_owned_event",
                return_value=original,
            ),
            patch(
                "smart_pantry.controllers.consumption.ConsumptionService.form_choices",
                return_value=_sample_choices(),
            ),
            patch(
                "smart_pantry.controllers.consumption.ConsumptionService.correct_direct",
                return_value=corrected,
            ),
            patch(
                "smart_pantry.controllers.consumption.ConsumptionService.delete_event",
                return_value=None,
            ) as mock_del,
        ):
            edit_page = self.client.get("/consumption/10/edit")
            self.assertEqual(edit_page.status_code, 200)
            csrf = _extract_csrf(edit_page.get_data(as_text=True))

            post_resp = self.client.post(
                "/consumption/10/edit",
                data={
                    "csrf_token": csrf,
                    "ingredient_id": "5",
                    "unit_id": "1",
                    "quantity": "120",
                },
            )
            self.assertEqual(post_resp.status_code, 302)

            del_resp = self.client.post(
                "/consumption/10/delete",
                json={},
                headers={"Accept": "application/json", "X-CSRF-Token": csrf},
            )
            self.assertEqual(del_resp.status_code, 200)
            self.assertEqual(del_resp.get_json()["event_id"], 10)
            mock_del.assert_called_once()

    def test_monthly_reports_html_and_json(self):
        self._login()
        report = MonthlyConsumptionReport(
            year=2026,
            month=12,
            range_start=datetime(2026, 12, 1),
            range_end=datetime(2027, 1, 1),
            event_counts=ConsumptionEventCounts(total=4, cooking=3, direct=1),
            ingredient_totals=(
                IngredientConsumptionTotal(
                    ingredient_id=5,
                    ingredient_name="Tomatoes",
                    unit_id=1,
                    unit_symbol="g",
                    quantity=Decimal("750"),
                ),
            ),
            most_cooked_recipes=(
                RecipeCookFrequency(recipe_id=7, recipe_title="Tomato Soup", cook_count=3),
            ),
        )
        with patch(
            "smart_pantry.controllers.consumption.ConsumptionService.monthly_report",
            return_value=report,
        ):
            html_resp = self.client.get("/reports?year=2026&month=12")
            self.assertEqual(html_resp.status_code, 200)
            html = html_resp.get_data(as_text=True)
            self.assertIn("Tomato Soup", html)
            self.assertIn("750", html)

            json_resp = self.client.get(
                "/reports?year=2026&month=12",
                headers={"Accept": "application/json"},
            )
            self.assertEqual(json_resp.status_code, 200)
            data = json_resp.get_json()
            self.assertEqual(data["event_counts"]["total"], 4)
            self.assertEqual(data["most_cooked_recipes"][0]["cook_count"], 3)


if __name__ == "__main__":
    unittest.main()

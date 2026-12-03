"""Offline controller and template tests for the recipe blueprint (Step 4)."""

from __future__ import annotations

from decimal import Decimal
import re
import unittest
from unittest.mock import patch
import uuid

from smart_pantry import create_app
from smart_pantry.config import TestConfig
from smart_pantry.core import security
from smart_pantry.core.errors import ValidationError
from smart_pantry.core.identifiers import new_uuid7
from smart_pantry.models.account import DietaryTag
from smart_pantry.models.recipe import (
    Recipe,
    RecipeDetail,
    RecipeIngredient,
    RecipeMatch,
    RecipeMatchLine,
)
from smart_pantry.services.recipe_service import RecipeService


_CSRF_INPUT_RE = re.compile(r'name="csrf_token"\s+value="([^"]+)"')
_FORM_OPTIONS = (
    ((14, "Tomato"),),
    ((1, "g", "mass"),),
    (DietaryTag(tag_id=1, name="Vegan"),),
)


def _extract_csrf(html: str) -> str:
    match = _CSRF_INPUT_RE.search(html)
    if not match:
        raise AssertionError("Expected csrf_token hidden input in HTML response")
    return match.group(1)


def _recipe(*, author_id: uuid.UUID, status: str = "draft") -> Recipe:
    return Recipe(
        recipe_id=7,
        author_id=author_id,
        title="Tomato Soup",
        instructions="Cook the tomatoes.",
        base_servings=2,
        prep_time_in_minutes=10,
        status=status,
    )


def _detail(*, author_id: uuid.UUID, status: str = "draft") -> RecipeDetail:
    return RecipeDetail(
        recipe=_recipe(author_id=author_id, status=status),
        ingredients=(
            RecipeIngredient(
                recipe_id=7,
                ingredient_id=14,
                unit_id=1,
                required_quantity=Decimal("500.000000"),
            ),
        ),
        dietary_tags=(DietaryTag(tag_id=1, name="Vegan"),),
    )


class RecipeControllerOfflineTests(unittest.TestCase):
    def setUp(self):
        self.member_id = new_uuid7()
        self.admin_id = new_uuid7()
        self.users = {
            self.member_id: security.AuthenticatedUser(
                user_id=self.member_id,
                full_name="Member One",
                normalized_email="member@example.test",
                role="member",
                is_active=True,
                token_version=0,
            ),
            self.admin_id: security.AuthenticatedUser(
                user_id=self.admin_id,
                full_name="Admin One",
                normalized_email="admin@example.test",
                role="admin",
                is_active=True,
                token_version=0,
            ),
        }
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": TestConfig.SECRET_KEY,
                "SESSION_COOKIE_SECURE": False,
            },
            user_loader=lambda uid: self.users.get(uid),
        )
        self.client = self.app.test_client()

    def _set_session_cookie(self, user: security.AuthenticatedUser) -> None:
        with self.app.app_context():
            token = security.create_access_token(
                user.user_id, user.role, user.token_version
            )
        self.client.set_cookie(self.app.config["JWT_COOKIE_NAME"], token)

    def test_public_index_renders_search_form(self):
        with patch.object(
            RecipeService, "search_recipes", return_value=([], 0)
        ), patch.object(
            RecipeService, "get_form_options", return_value=_FORM_OPTIONS
        ):
            response = self.client.get("/recipes/")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("Recipe catalog", body)
        self.assertIn('name="q"', body)
        self.assertIn('name="tag_ids"', body)
        self.assertIn("No recipes match these filters.", body)

    def test_protected_routes_require_authentication(self):
        member_paths = [
            ("GET", "/recipes/new"),
            ("GET", "/recipes/mine"),
            ("GET", "/recipes/7/edit"),
            ("POST", "/recipes/"),
            ("POST", "/recipes/7/edit"),
            ("POST", "/recipes/7/lines"),
            ("POST", "/recipes/7/lines/14/delete"),
            ("POST", "/recipes/7/tags"),
            ("POST", "/recipes/7/publish"),
            ("POST", "/recipes/7/unpublish"),
            ("POST", "/recipes/7/delete"),
            ("POST", "/recipes/7/moderate"),
        ]
        for method, path in member_paths:
            with self.subTest(method=method, path=path):
                self.assertEqual(self.client.open(path, method=method).status_code, 401)

    def test_create_requires_csrf_and_reports_validation_errors(self):
        self._set_session_cookie(self.users[self.member_id])
        response = self.client.post(
            "/recipes/", data={"title": "Soup", "base_servings": "2"}
        )
        self.assertEqual(response.status_code, 403)

        with patch.object(RecipeService, "get_form_options", return_value=_FORM_OPTIONS):
            form_html = self.client.get("/recipes/new").get_data(as_text=True)
        csrf = _extract_csrf(form_html)

        with patch.object(
            RecipeService, "create_recipe", return_value=_recipe(author_id=self.member_id)
        ) as create:
            response = self.client.post(
                "/recipes/",
                data={
                    "csrf_token": csrf,
                    "title": "Tomato Soup",
                    "base_servings": "2",
                    "instructions": "Cook.",
                    "prep_time_in_minutes": "10",
                },
            )
        self.assertEqual(response.status_code, 302)
        self.assertIn("/recipes/7/edit", response.headers["Location"])
        create.assert_called_once()

        with patch.object(
            RecipeService,
            "create_recipe",
            side_effect=ValidationError(
                "Please review the recipe fields.",
                field_errors={"title": "Title cannot be blank."},
            ),
        ), patch.object(
            RecipeService, "get_form_options", return_value=_FORM_OPTIONS
        ):
            invalid = self.client.post(
                "/recipes/",
                data={"csrf_token": csrf, "title": "", "base_servings": "2"},
            )
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("Title cannot be blank.", invalid.get_data(as_text=True))

    def test_detail_scales_amounts_and_shows_pantry_status(self):
        self._set_session_cookie(self.users[self.member_id])
        match = RecipeMatch(
            recipe=_recipe(author_id=self.member_id, status="published"),
            full_match=True,
            shortage_line_count=0,
            expiring_line_count=1,
            lines=(
                RecipeMatchLine(
                    ingredient_id=14,
                    ingredient_name="Tomato",
                    required_quantity=Decimal("1000.000000"),
                    unit_id=1,
                    unit_symbol="g",
                    available_quantity=Decimal("1000.000000"),
                    shortage_quantity=Decimal("0.000000"),
                    uses_expiring_stock=True,
                ),
            ),
        )
        with patch.object(
            RecipeService,
            "get_recipe",
            return_value=_detail(author_id=self.member_id, status="published"),
        ), patch.object(
            RecipeService, "get_form_options", return_value=_FORM_OPTIONS
        ), patch.object(
            RecipeService, "match_recipe", return_value=match
        ), patch.object(RecipeService, "missing_items", return_value=[]):
            response = self.client.get("/recipes/7?servings=4")
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertIn("1000.000000 g", body)
        self.assertIn("Ready to cook", body)
        self.assertIn("soon-expiring", body)

    def test_moderation_requires_admin(self):
        csrf = _extract_csrf(self.client.get("/auth/login").get_data(as_text=True))
        self._set_session_cookie(self.users[self.member_id])
        self.assertEqual(
            self.client.post(
                "/recipes/7/moderate", data={"csrf_token": csrf, "reason": "Spam"}
            ).status_code,
            403,
        )

        self._set_session_cookie(self.users[self.admin_id])
        with patch.object(RecipeService, "moderate_recipe") as moderate:
            response = self.client.post(
                "/recipes/7/moderate",
                data={"csrf_token": csrf, "reason": "Needs sources"},
            )
        self.assertEqual(response.status_code, 302)
        moderate.assert_called_once_with(
            self.admin_id, 7, reason="Needs sources"
        )

    def test_mine_and_edit_render_owned_recipes(self):
        self._set_session_cookie(self.users[self.member_id])
        with patch.object(
            RecipeService, "list_my_recipes", return_value=([_recipe(author_id=self.member_id)], 1)
        ):
            mine = self.client.get("/recipes/mine")
        self.assertEqual(mine.status_code, 200)
        self.assertIn("My recipes", mine.get_data(as_text=True))

        with patch.object(
            RecipeService,
            "get_owned_detail",
            return_value=_detail(author_id=self.member_id),
        ), patch.object(RecipeService, "get_form_options", return_value=_FORM_OPTIONS):
            edit = self.client.get("/recipes/7/edit")
        self.assertEqual(edit.status_code, 200)
        body = edit.get_data(as_text=True)
        self.assertIn("Edit recipe", body)
        self.assertIn("Ingredient lines", body)
        _extract_csrf(body)


if __name__ == "__main__":
    unittest.main()

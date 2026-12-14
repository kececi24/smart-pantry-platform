"""Deterministic fixed-seed functional and benchmark dataset generator (WBS-2.3).

Produces reproducible fictional datasets satisfying every schema constraint in
migrations/001_initial_schema.up.sql:
  - Functional dataset matching Milestone2.md Section 7 counts (14 domain tables)
  - Pantry benchmark fixture (100,000 PantryItems rows for NFR-04)
  - Recipe benchmark fixture (50,000 RecipeIngredients lines for NFR-05)

All SQL writes use handwritten parameterized %s queries through mysqlclient.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
import random
from typing import Iterator
import uuid

from smart_pantry.core.identifiers import uuid_to_db
from smart_pantry.core.images import feed_upload_dir, remove_images
from smart_pantry.core.security import hash_password
from smart_pantry.models.pantry import QUANTITY_QUANTUM
from smart_pantry.seed_data import (
    CURATED_INGREDIENTS,
    INGREDIENTS_BY_ID,
    MODERATION_REASONS,
    PREPARATION_NOTES,
    RECIPE_ADJECTIVES,
    RECIPE_DISH_TYPES,
    REFERENCE_UNITS,
    SEED_DIETARY_TAGS,
    STORAGE_LOCATIONS,
    UNITS_BY_DIMENSION,
    UNITS_BY_ID,
)


DEFAULT_SEED = 20261201
DEFAULT_REFERENCE_DATE = date(2026, 12, 1)
DEMO_ADMIN_PASSWORD = "AdminDemo!2026"
DEMO_MEMBER_PASSWORD = "MemberDemo!2026"

FIRST_NAMES: tuple[str, ...] = (
    "Elif", "Mert", "Derya", "Bora", "Zeynep", "Kerem", "Selin", "Arda",
    "Deniz", "Ege", "Ceren", "Kaan", "Defne", "Emre", "Irem", "Berk",
    "Nehir", "Ozan", "Asli", "Tuna", "Yagmur", "Eren", "Melis", "Baris",
    "Naz", "Alp", "Cem", "Sude", "Umut", "Ece",
)

LAST_NAMES: tuple[str, ...] = (
    "Yilmaz", "Kaya", "Demir", "Sahin", "Celik", "Yildiz", "Aydin", "Ozdemir",
    "Arslan", "Dogan", "Kilic", "Aslan", "Cetin", "Kara", "Koc", "Kurt",
    "Ozkan", "Simsek", "Polat", "Acar", "Erkan", "Akin", "Gunes", "Bozkurt",
)

SHOPPING_LIST_TITLES: tuple[str, ...] = (
    "Weekly Groceries",
    "Midweek Restock",
    "Weekend Cooking",
    "Pantry Essentials",
    "Fresh Produce Run",
    "Sunday Meal Prep",
    "Quick Dinner Items",
    "Bulk Staples",
)


def deterministic_uuid7(rng: random.Random, timestamp_ms: int) -> uuid.UUID:
    """Create a reproducible RFC 9562 UUIDv7 from a seeded RNG and timestamp."""
    if timestamp_ms < 0 or timestamp_ms >= (1 << 48):
        raise OverflowError("UUIDv7 timestamp out of 48-bit range")
    random_a = rng.getrandbits(12)
    random_b = rng.getrandbits(62)
    value = (
        (timestamp_ms << 80)
        | (0x7 << 76)
        | (random_a << 64)
        | (0b10 << 62)
        | random_b
    )
    return uuid.UUID(int=value)


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(QUANTITY_QUANTUM, rounding=ROUND_HALF_UP)


def _compatible_unit_for_ingredient(rng: random.Random, ingredient_id: int) -> int:
    spec = INGREDIENTS_BY_ID[ingredient_id]
    default_unit = UNITS_BY_ID[spec.default_unit_id]
    dimension = default_unit.measurement_type
    if dimension == "mass":
        return rng.choices([1, 2], weights=[82, 18], k=1)[0]
    if dimension == "volume":
        return rng.choices([4, 5, 6, 7, 8], weights=[55, 18, 8, 9, 10], k=1)[0]
    return rng.choices([9, 10], weights=[85, 15], k=1)[0]


def _realistic_quantity(rng: random.Random, unit_id: int) -> Decimal:
    if unit_id == 1:  # g
        return _quantize(Decimal(rng.choice([100, 150, 200, 250, 300, 400, 500, 750, 1000])))
    if unit_id == 2:  # kg
        return _quantize(Decimal(rng.choice(["0.5", "1", "1.5", "2", "2.5"])))
    if unit_id == 3:  # mg
        return _quantize(Decimal(rng.choice([250, 500, 1000])))
    if unit_id == 4:  # ml
        return _quantize(Decimal(rng.choice([100, 200, 250, 330, 500, 750, 1000])))
    if unit_id == 5:  # l
        return _quantize(Decimal(rng.choice(["0.5", "1", "1.5", "2"])))
    if unit_id == 6:  # tsp
        return _quantize(Decimal(rng.choice(["1", "1.5", "2", "3"])))
    if unit_id == 7:  # tbsp
        return _quantize(Decimal(rng.choice(["1", "2", "3", "4"])))
    if unit_id == 8:  # cup
        return _quantize(Decimal(rng.choice(["0.5", "1", "1.5", "2", "3"])))
    if unit_id == 9:  # pc
        return _quantize(Decimal(rng.choice([1, 2, 3, 4, 6, 8, 12])))
    return _quantize(Decimal(rng.choice(["0.5", "1", "2"])))  # dozen


def _recipe_quantity(rng: random.Random, unit_id: int) -> Decimal:
    if unit_id == 1:  # g
        return _quantize(Decimal(rng.choice([20, 30, 50, 75, 100, 120, 150, 200, 250, 300])))
    if unit_id == 2:  # kg
        return _quantize(Decimal(rng.choice(["0.25", "0.5", "0.75", "1"])))
    if unit_id == 4:  # ml
        return _quantize(Decimal(rng.choice([15, 30, 50, 100, 150, 200, 250, 400])))
    if unit_id == 5:  # l
        return _quantize(Decimal(rng.choice(["0.25", "0.5", "1"])))
    if unit_id == 6:  # tsp
        return _quantize(Decimal(rng.choice(["0.5", "1", "1.5", "2"])))
    if unit_id == 7:  # tbsp
        return _quantize(Decimal(rng.choice(["1", "2", "3"])))
    if unit_id == 8:  # cup
        return _quantize(Decimal(rng.choice(["0.25", "0.5", "1", "1.5"])))
    if unit_id == 9:  # pc
        return _quantize(Decimal(rng.choice([1, 2, 3, 4])))
    return _quantize(Decimal("0.5"))


@dataclass
class FunctionalSeedDataset:
    seed: int
    reference_date: date
    units: list[dict]
    dietary_tags: list[dict]
    users: list[dict]
    user_preferences: list[dict]
    ingredients: list[dict]
    pantry_items: list[dict]
    recipes: list[dict]
    recipe_ingredients: list[dict]
    user_dietary_tags: list[dict]
    recipe_dietary_tags: list[dict]
    shopping_lists: list[dict]
    shopping_list_items: list[dict]
    consumption_events: list[dict]
    consumption_items: list[dict]

    def counts(self) -> dict[str, int]:
        return {
            "Units": len(self.units),
            "DietaryTags": len(self.dietary_tags),
            "Users": len(self.users),
            "UserPreferences": len(self.user_preferences),
            "Ingredients": len(self.ingredients),
            "PantryItems": len(self.pantry_items),
            "Recipes": len(self.recipes),
            "RecipeIngredients": len(self.recipe_ingredients),
            "UserDietaryTags": len(self.user_dietary_tags),
            "RecipeDietaryTags": len(self.recipe_dietary_tags),
            "ShoppingLists": len(self.shopping_lists),
            "ShoppingListItems": len(self.shopping_list_items),
            "ConsumptionEvents": len(self.consumption_events),
            "ConsumptionItems": len(self.consumption_items),
        }


def _compute_compatible_tags_for_ingredients(ingredient_ids: list[int]) -> list[int]:
    specs = [INGREDIENTS_BY_ID[iid] for iid in ingredient_ids]
    tag_ids: list[int] = []
    if all(s.vegan for s in specs):
        tag_ids.append(1)
    if all(s.vegetarian for s in specs):
        tag_ids.append(2)
    if all(s.gluten_free for s in specs):
        tag_ids.append(3)
    if all(s.dairy_free for s in specs):
        tag_ids.append(4)
    if all(s.nut_free for s in specs):
        tag_ids.append(5)
    if all(s.egg_free for s in specs):
        tag_ids.append(6)
    if all(s.soy_free for s in specs):
        tag_ids.append(7)
    if all(s.pescatarian for s in specs):
        tag_ids.append(8)
    return tag_ids


def generate_functional_dataset(
    *,
    seed: int = DEFAULT_SEED,
    reference_date: date = DEFAULT_REFERENCE_DATE,
    hash_passwords: bool = True,
) -> FunctionalSeedDataset:
    """Build the reproducible 14-table functional dataset matching Milestone2.md."""
    rng = random.Random(seed)
    base_ts_ms = int(
        datetime.combine(reference_date - timedelta(days=90), time(9, 0)).timestamp() * 1000
    )

    units = [
        {
            "unit_id": u.unit_id,
            "symbol": u.symbol,
            "full_name": u.full_name,
            "measurement_type": u.measurement_type,
            "base_multiplier": u.base_multiplier,
        }
        for u in REFERENCE_UNITS
    ]
    dietary_tags = [{"tag_id": t.tag_id, "name": t.name} for t in SEED_DIETARY_TAGS]

    # Pre-compute Argon2id hashes once per fixture role (or placeholder in fast unit mode).
    # Note: Argon2id salts are random by design; when hash_passwords=False tests check
    # byte-for-byte determinism across all columns without Argon2id salt variance.
    admin_hash = (
        hash_password(DEMO_ADMIN_PASSWORD)
        if hash_passwords
        else "$argon2id$v=19$m=65536,t=3,p=4$deterministic$adminhash"
    )
    member_hash = (
        hash_password(DEMO_MEMBER_PASSWORD)
        if hash_passwords
        else "$argon2id$v=19$m=65536,t=3,p=4$deterministic$memberhash"
    )

    # 1. Users (102: 2 admins + 100 members, 4 disabled members) + UserPreferences (102)
    users: list[dict] = []
    user_preferences: list[dict] = []
    sort_orders = ("expiry", "title", "prep_time")

    for idx in range(1, 103):
        is_admin = idx <= 2
        uid = deterministic_uuid7(rng, base_ts_ms + idx * 1000)
        created_at = datetime.combine(
            reference_date - timedelta(days=90 - (idx % 45)),
            time(8 + (idx % 12), idx % 60),
        )
        if is_admin:
            full_name = f"Admin {FIRST_NAMES[idx - 1]} {LAST_NAMES[idx - 1]}"
            email = f"admin{idx}@pantrypal.test"
            role = "admin"
            is_active = 1
            pw_hash = admin_hash
        else:
            member_num = idx - 2
            first = FIRST_NAMES[(member_num - 1) % len(FIRST_NAMES)]
            last = LAST_NAMES[((member_num - 1) // len(FIRST_NAMES) + member_num) % len(LAST_NAMES)]
            full_name = f"{first} {last}"
            email = f"member{member_num:03d}@pantrypal.test"
            role = "member"
            is_active = 0 if member_num > 96 else 1
            pw_hash = member_hash

        users.append(
            {
                "user_id": uid,
                "user_id_bytes": uuid_to_db(uid),
                "full_name": full_name,
                "normalized_email": email,
                "password_hash": pw_hash,
                "role": role,
                "is_active": is_active,
                "token_version": 0,
                "created_at": created_at,
                "updated_at": created_at,
            }
        )
        user_preferences.append(
            {
                "user_id": uid,
                "user_id_bytes": uuid_to_db(uid),
                "expiry_alert_days": rng.choice([3, 5, 7, 7, 10, 14]),
                "preferred_sort_order": rng.choice(sort_orders),
                "updated_at": created_at,
            }
        )

    admin_ids = [u["user_id"] for u in users if u["role"] == "admin"]
    active_member_ids = [
        u["user_id"] for u in users if u["role"] == "member" and u["is_active"] == 1
    ]
    all_member_ids = [u["user_id"] for u in users if u["role"] == "member"]

    # 2. Ingredients (120: 25 reference + 95 curated)
    ingredients: list[dict] = []
    for spec in CURATED_INGREDIENTS:
        creator = None if spec.ingredient_id <= 25 else admin_ids[spec.ingredient_id % len(admin_ids)]
        ingredients.append(
            {
                "ingredient_id": spec.ingredient_id,
                "name": spec.name,
                "category": spec.category,
                "default_unit_id": spec.default_unit_id,
                "created_by": creator,
                "created_by_bytes": uuid_to_db(creator) if creator else None,
            }
        )

    # 3. UserDietaryTags (80 assignments across members with 0, 1, or multiple tags)
    user_dietary_tags: list[dict] = []
    tag_ids_all = [t["tag_id"] for t in dietary_tags]
    seen_user_tags: set[tuple[uuid.UUID, int]] = set()
    # Distribute 80 tags across first 50 active members (leaving others with 0 tags)
    for member_idx in range(50):
        uid = active_member_ids[member_idx]
        count = 1 if member_idx < 25 else (2 if member_idx < 45 else 3)
        chosen = rng.sample(tag_ids_all, k=count)
        for tid in chosen:
            if len(user_dietary_tags) >= 80:
                break
            pair = (uid, tid)
            if pair not in seen_user_tags:
                seen_user_tags.add(pair)
                user_dietary_tags.append(
                    {"user_id": uid, "user_id_bytes": uuid_to_db(uid), "tag_id": tid}
                )
        if len(user_dietary_tags) >= 80:
            break

    # 4. Recipes (200) & RecipeIngredients (1,600 -> 8 lines/recipe on average)
    recipes: list[dict] = []
    recipe_ingredients: list[dict] = []
    recipe_dietary_tags: list[dict] = []
    all_ingredient_ids = [item.ingredient_id for item in CURATED_INGREDIENTS]

    # Exact line counts summing to 1,600 across 200 recipes (every recipe gets 6..10 lines)
    line_counts = [8] * 200
    for i in range(40):
        line_counts[i] = 6
        line_counts[40 + i] = 10
    rng.shuffle(line_counts)

    for recipe_id in range(1, 201):
        author = active_member_ids[(recipe_id - 1) % len(active_member_ids)]
        adj = RECIPE_ADJECTIVES[(recipe_id - 1) % len(RECIPE_ADJECTIVES)]
        dish = RECIPE_DISH_TYPES[((recipe_id - 1) // len(RECIPE_ADJECTIVES)) % len(RECIPE_DISH_TYPES)]
        n_lines = line_counts[recipe_id - 1]
        chosen_ingredients = rng.sample(all_ingredient_ids, k=n_lines)
        lead_ingredient = INGREDIENTS_BY_ID[chosen_ingredients[0]].name
        title = f"{adj} {lead_ingredient} {dish} #{recipe_id}"

        # Mix: 160 published, 25 drafts, 15 moderated drafts
        if recipe_id <= 160:
            status = "published"
            moderation_reason = None
            instructions = (
                f"1. Prepare {lead_ingredient.lower()} and remaining ingredients.\n"
                f"2. Cook together until tender and well seasoned.\n"
                f"3. Serve warm in {rng.choice([2, 4])} portions."
            )
        elif recipe_id <= 185:
            status = "draft"
            moderation_reason = None
            instructions = (
                None
                if recipe_id % 5 == 0
                else f"Draft steps for {title.lower()}: combine and simmer gently."
            )
        else:
            status = "draft"
            moderation_reason = MODERATION_REASONS[recipe_id % len(MODERATION_REASONS)]
            instructions = f"Initial draft for {title.lower()} awaiting moderation edits."

        created_at = datetime.combine(
            reference_date - timedelta(days=rng.randint(5, 85)),
            time(rng.randint(7, 21), rng.randint(0, 59)),
        )
        recipes.append(
            {
                "recipe_id": recipe_id,
                "author_id": author,
                "author_id_bytes": uuid_to_db(author),
                "title": title,
                "instructions": instructions,
                "base_servings": rng.choice([1, 2, 2, 4, 4, 6]),
                "prep_time_in_minutes": rng.choice([None, 15, 20, 25, 30, 40, 45, 60]),
                "status": status,
                "moderation_reason": moderation_reason,
                "created_at": created_at,
                "updated_at": created_at,
            }
        )

        for iid in chosen_ingredients:
            unit_id = _compatible_unit_for_ingredient(rng, iid)
            recipe_ingredients.append(
                {
                    "recipe_id": recipe_id,
                    "ingredient_id": iid,
                    "unit_id": unit_id,
                    "required_quantity": _recipe_quantity(rng, unit_id),
                    "preparation_note": rng.choice(PREPARATION_NOTES),
                }
            )

        # Assign consistent dietary tags (collect up to 260 total across recipes)
        compatible_tags = _compute_compatible_tags_for_ingredients(chosen_ingredients)
        if compatible_tags and recipe_id % 4 != 0:
            take = min(len(compatible_tags), rng.choice([1, 2, 3]))
            for tid in rng.sample(compatible_tags, k=take):
                recipe_dietary_tags.append({"recipe_id": recipe_id, "tag_id": tid})

    # Trim or top up recipe_dietary_tags to exactly 260 while preserving consistency
    if len(recipe_dietary_tags) > 260:
        recipe_dietary_tags = recipe_dietary_tags[:260]
    elif len(recipe_dietary_tags) < 260:
        existing_pairs = {(r["recipe_id"], r["tag_id"]) for r in recipe_dietary_tags}
        lines_by_recipe: dict[int, list[int]] = defaultdict(list)
        for line in recipe_ingredients:
            lines_by_recipe[line["recipe_id"]].append(line["ingredient_id"])
        for recipe_id in range(1, 201):
            for tid in _compute_compatible_tags_for_ingredients(lines_by_recipe[recipe_id]):
                if len(recipe_dietary_tags) >= 260:
                    break
                if (recipe_id, tid) not in existing_pairs:
                    existing_pairs.add((recipe_id, tid))
                    recipe_dietary_tags.append({"recipe_id": recipe_id, "tag_id": tid})
            if len(recipe_dietary_tags) >= 260:
                break

    # 5. PantryItems (3,000 lots across members: ~30 lots/member, multiple lots per ingredient)
    pantry_items: list[dict] = []
    pantry_by_user: dict[uuid.UUID, list[dict]] = defaultdict(list)
    pantry_by_user_ingredient: dict[tuple[uuid.UUID, int], list[dict]] = defaultdict(list)

    for lot_id in range(1, 3001):
        owner = all_member_ids[(lot_id - 1) % len(all_member_ids)]
        # Bias toward ingredients 1..40 so members frequently own multiple lots per ingredient
        if lot_id % 3 != 0:
            iid = rng.randint(1, 40)
        else:
            iid = rng.randint(41, 120)
        unit_id = _compatible_unit_for_ingredient(rng, iid)
        initial_qty = _realistic_quantity(rng, unit_id)

        # Distribution of expiry states: fresh, expiring, expired, unknown (NULL), depleted
        bucket = lot_id % 20
        if bucket in (0, 1):
            # Expired
            exp_date: date | None = reference_date - timedelta(days=rng.randint(1, 30))
            remaining_qty = initial_qty
        elif bucket in (2, 3, 4):
            # Expiring within 0..7 days
            exp_date = reference_date + timedelta(days=rng.randint(0, 7))
            remaining_qty = initial_qty
        elif bucket in (5, 6):
            # Unknown expiration date
            exp_date = None
            remaining_qty = initial_qty
        elif bucket == 7:
            # Already depleted (candidate for empty-lot deletion testing)
            exp_date = reference_date + timedelta(days=rng.randint(10, 60))
            remaining_qty = Decimal("0.000000")
        else:
            # Fresh available stock
            exp_date = reference_date + timedelta(days=rng.randint(8, 180))
            remaining_qty = initial_qty

        created_at = datetime.combine(
            reference_date - timedelta(days=rng.randint(1, 90)),
            time(rng.randint(7, 22), rng.randint(0, 59), rng.randint(0, 59)),
        )
        lot = {
            "pantry_item_id": lot_id,
            "user_id": owner,
            "user_id_bytes": uuid_to_db(owner),
            "ingredient_id": iid,
            "unit_id": unit_id,
            "initial_quantity": initial_qty,
            "remaining_quantity": remaining_qty,
            "storage_location": rng.choice(STORAGE_LOCATIONS),
            "expiration_date": exp_date,
            "created_at": created_at,
            "updated_at": created_at,
        }
        pantry_items.append(lot)
        pantry_by_user[owner].append(lot)
        pantry_by_user_ingredient[(owner, iid)].append(lot)

    # 6. ShoppingLists (180) & ShoppingListItems (1,200)
    shopping_lists: list[dict] = []
    shopping_list_items: list[dict] = []
    claimed_confirmed_lots: set[int] = set()

    # Migration 003 lineage: every third list is a recipe-shortage list. Its lines
    # point at the lowest-numbered published recipe that uses the ingredient. No
    # rng call is made here, so the rest of the fixed-seed dataset is unchanged.
    published_recipe_by_ingredient: dict[int, int] = {}
    published_ids = {r["recipe_id"] for r in recipes if r["status"] == "published"}
    for line in sorted(recipe_ingredients, key=lambda row: row["recipe_id"]):
        if line["recipe_id"] in published_ids:
            published_recipe_by_ingredient.setdefault(line["ingredient_id"], line["recipe_id"])

    # Exact item counts summing to 1,200 across 180 lists: 120 lists * 7 + 60 lists * 6 = 1,200
    list_item_counts = [7] * 120 + [6] * 60
    rng.shuffle(list_item_counts)

    for list_id in range(1, 181):
        owner = active_member_ids[(list_id - 1) % len(active_member_ids)]
        status = "archived" if list_id % 4 == 0 else "open"
        created_at = datetime.combine(
            reference_date - timedelta(days=rng.randint(1, 75)),
            time(rng.randint(8, 20), rng.randint(0, 59)),
        )
        shopping_lists.append(
            {
                "list_id": list_id,
                "user_id": owner,
                "user_id_bytes": uuid_to_db(owner),
                "title": f"{SHOPPING_LIST_TITLES[list_id % len(SHOPPING_LIST_TITLES)]} #{list_id}",
                "status": status,
                "created_at": created_at,
                "updated_at": created_at,
            }
        )

        # Pick unique ingredients for this list
        n_items = list_item_counts[list_id - 1]
        owned_ingredients = sorted({lot["ingredient_id"] for lot in pantry_by_user[owner]})
        chosen_for_list: list[int] = []
        if owned_ingredients:
            take_owned = min(len(owned_ingredients), max(1, n_items // 2))
            chosen_for_list.extend(rng.sample(owned_ingredients, k=take_owned))
        remaining_needed = n_items - len(chosen_for_list)
        if remaining_needed > 0:
            pool = [iid for iid in all_ingredient_ids if iid not in chosen_for_list]
            chosen_for_list.extend(rng.sample(pool, k=remaining_needed))

        for pos, iid in enumerate(chosen_for_list):
            unit_id = _compatible_unit_for_ingredient(rng, iid)
            qty = _realistic_quantity(rng, unit_id)
            is_purchased = 0
            confirmed_lot_id: int | None = None

            if pos == 0:
                # Try confirming against an unclaimed owned lot of the same ingredient
                candidates = [
                    lot
                    for lot in pantry_by_user_ingredient[(owner, iid)]
                    if lot["pantry_item_id"] not in claimed_confirmed_lots
                ]
                if candidates:
                    chosen_lot = candidates[0]
                    claimed_confirmed_lots.add(chosen_lot["pantry_item_id"])
                    is_purchased = 1
                    confirmed_lot_id = chosen_lot["pantry_item_id"]
                    unit_id = chosen_lot["unit_id"]
                    qty = chosen_lot["initial_quantity"]
            elif pos == 1 and (list_id % 2 == 0):
                # Marked purchased, not yet confirmed into pantry
                is_purchased = 1
                confirmed_lot_id = None

            shopping_list_items.append(
                {
                    "list_id": list_id,
                    "ingredient_id": iid,
                    "unit_id": unit_id,
                    "quantity": qty,
                    "is_purchased": is_purchased,
                    "purchased_pantry_item_id": confirmed_lot_id,
                    "source_recipe_id": (
                        published_recipe_by_ingredient.get(iid) if list_id % 3 == 0 else None
                    ),
                    "created_at": created_at,
                    "updated_at": created_at,
                }
            )

    # 7. ConsumptionEvents (600) & ConsumptionItems (1,800) with FIFO deductions
    consumption_events: list[dict] = []
    consumption_items: list[dict] = []
    published_recipe_ids = [r["recipe_id"] for r in recipes if r["status"] == "published"]

    # Pre-sort each user's lots in FIFO order (created_at, pantry_item_id)
    for uid in pantry_by_user:
        pantry_by_user[uid].sort(key=lambda lot: (lot["created_at"], lot["pantry_item_id"]))

    for event_id in range(1, 601):
        owner = active_member_ids[(event_id - 1) % len(active_member_ids)]
        is_cooking = (event_id % 3 != 0)
        event_type = "cooking" if is_cooking else "direct"
        recipe_id = (
            published_recipe_ids[(event_id - 1) % len(published_recipe_ids)]
            if is_cooking
            else None
        )
        servings_cooked = rng.choice([1, 2, 2, 3, 4]) if is_cooking else None
        # Distribute across 4 calendar months ending in reference_date's month
        consumed_at = datetime.combine(
            reference_date - timedelta(days=rng.randint(0, 110)),
            time(rng.randint(8, 22), rng.randint(0, 59), rng.randint(0, 59)),
        )

        # Pick 3 distinct owned lots with positive remaining_quantity (FIFO order)
        eligible_lots = [
            lot
            for lot in pantry_by_user[owner]
            if lot["remaining_quantity"] > Decimal("0.010000")
        ]
        # Ensure we always have 3 lots for exact 1,800 ConsumptionItems
        if len(eligible_lots) < 3:
            # Top up initial & remaining slightly on the first few owned lots if needed
            for lot in pantry_by_user[owner][:3]:
                if lot["remaining_quantity"] <= Decimal("0.010000"):
                    lot["initial_quantity"] = _quantize(lot["initial_quantity"] + Decimal("5.000000"))
                    lot["remaining_quantity"] = _quantize(lot["remaining_quantity"] + Decimal("5.000000"))
            eligible_lots = [
                lot
                for lot in pantry_by_user[owner]
                if lot["remaining_quantity"] > Decimal("0.010000")
            ]

        selected_lots = eligible_lots[:3]
        consumption_events.append(
            {
                "event_id": event_id,
                "user_id": owner,
                "user_id_bytes": uuid_to_db(owner),
                "recipe_id": recipe_id,
                "event_type": event_type,
                "servings_cooked": servings_cooked,
                "consumed_at": consumed_at,
            }
        )

        for lot in selected_lots:
            avail = lot["remaining_quantity"]
            fraction = Decimal(rng.choice(["0.10", "0.15", "0.20", "0.25"]))
            deduction = _quantize(avail * fraction)
            if deduction <= Decimal("0"):
                deduction = min(avail, Decimal("0.001000"))
            lot["remaining_quantity"] = _quantize(avail - deduction)
            consumption_items.append(
                {
                    "event_id": event_id,
                    "pantry_item_id": lot["pantry_item_id"],
                    "quantity_deducted": deduction,
                }
            )

    return FunctionalSeedDataset(
        seed=seed,
        reference_date=reference_date,
        units=units,
        dietary_tags=dietary_tags,
        users=users,
        user_preferences=user_preferences,
        ingredients=ingredients,
        pantry_items=pantry_items,
        recipes=recipes,
        recipe_ingredients=recipe_ingredients,
        user_dietary_tags=user_dietary_tags,
        recipe_dietary_tags=recipe_dietary_tags,
        shopping_lists=shopping_lists,
        shopping_list_items=shopping_list_items,
        consumption_events=consumption_events,
        consumption_items=consumption_items,
    )


def iter_pantry_benchmark_batches(
    user_ids: list[uuid.UUID],
    *,
    seed: int = DEFAULT_SEED,
    reference_date: date = DEFAULT_REFERENCE_DATE,
    total_rows: int = 100_000,
    batch_size: int = 5_000,
) -> Iterator[list[tuple]]:
    """Yield deterministic batches of PantryItems rows for NFR-04 (100,000 rows).

    30% of lots belong to user_ids[0] (the primary benchmark account) so
    owner-scoped search and expiration queries exercise large per-user indexes,
    while 70% are distributed across the remaining accounts.
    """
    if not user_ids:
        raise ValueError("At least one user_id is required to generate pantry benchmark rows.")
    rng = random.Random(seed + 404)
    user_bytes = [uuid_to_db(uid) for uid in user_ids]
    primary_user = user_bytes[0]
    other_users = user_bytes[1:] or [primary_user]
    ingredient_ids = [item.ingredient_id for item in CURATED_INGREDIENTS]
    base_dt = datetime.combine(reference_date, time(10, 0))

    produced = 0
    while produced < total_rows:
        chunk_len = min(batch_size, total_rows - produced)
        batch: list[tuple] = []
        for idx in range(chunk_len):
            row_num = produced + idx
            owner_bytes = primary_user if (row_num % 10 < 3) else other_users[row_num % len(other_users)]
            iid = ingredient_ids[rng.randrange(len(ingredient_ids))]
            unit_id = _compatible_unit_for_ingredient(rng, iid)
            initial_qty = _realistic_quantity(rng, unit_id)

            bucket = row_num % 10
            if bucket == 0:
                exp_date: date | None = reference_date - timedelta(days=rng.randint(1, 45))
                remaining_qty = initial_qty
            elif bucket in (1, 2):
                exp_date = reference_date + timedelta(days=rng.randint(0, 7))
                remaining_qty = initial_qty
            elif bucket == 3:
                exp_date = None
                remaining_qty = initial_qty
            elif bucket == 4:
                exp_date = reference_date + timedelta(days=rng.randint(5, 90))
                remaining_qty = Decimal("0.000000")
            else:
                exp_date = reference_date + timedelta(days=rng.randint(8, 240))
                remaining_qty = _quantize(initial_qty * Decimal(rng.choice(["0.25", "0.5", "0.75", "1"])))

            created_at = base_dt - timedelta(days=rng.randint(0, 180), minutes=rng.randint(0, 1400))
            location = STORAGE_LOCATIONS[row_num % len(STORAGE_LOCATIONS)]
            batch.append(
                (
                    owner_bytes,
                    iid,
                    unit_id,
                    initial_qty,
                    remaining_qty,
                    location,
                    exp_date,
                    created_at,
                    created_at,
                )
            )
        produced += chunk_len
        yield batch


def iter_recipe_benchmark_batches(
    author_ids: list[uuid.UUID],
    *,
    seed: int = DEFAULT_SEED,
    reference_date: date = DEFAULT_REFERENCE_DATE,
    total_lines: int = 50_000,
    lines_per_recipe: int = 10,
    start_recipe_id: int = 1001,
    batch_recipes: int = 250,
) -> Iterator[tuple[list[tuple], list[tuple]]]:
    """Yield deterministic (recipe_rows, recipe_ingredient_rows) for NFR-05 (50,000 lines)."""
    if not author_ids:
        raise ValueError("At least one author_id is required to generate recipe benchmark rows.")
    if lines_per_recipe < 1 or lines_per_recipe > len(CURATED_INGREDIENTS):
        raise ValueError("lines_per_recipe must be between 1 and 120.")
    if total_lines % lines_per_recipe != 0:
        raise ValueError("total_lines must be divisible by lines_per_recipe.")

    rng = random.Random(seed + 505)
    author_bytes = [uuid_to_db(uid) for uid in author_ids]
    ingredient_ids = [item.ingredient_id for item in CURATED_INGREDIENTS]
    total_recipes = total_lines // lines_per_recipe
    base_dt = datetime.combine(reference_date, time(12, 0))

    produced_recipes = 0
    while produced_recipes < total_recipes:
        chunk = min(batch_recipes, total_recipes - produced_recipes)
        recipe_rows: list[tuple] = []
        line_rows: list[tuple] = []

        for offset in range(chunk):
            recipe_id = start_recipe_id + produced_recipes + offset
            owner = author_bytes[(produced_recipes + offset) % len(author_bytes)]
            adj = RECIPE_ADJECTIVES[recipe_id % len(RECIPE_ADJECTIVES)]
            dish = RECIPE_DISH_TYPES[(recipe_id // len(RECIPE_ADJECTIVES)) % len(RECIPE_DISH_TYPES)]
            created_at = base_dt - timedelta(days=rng.randint(0, 120))
            recipe_rows.append(
                (
                    recipe_id,
                    owner,
                    f"Benchmark {adj} {dish} #{recipe_id}",
                    f"1. Combine benchmark ingredients for recipe #{recipe_id}.\n2. Cook thoroughly and serve.",
                    rng.choice([2, 4, 6]),
                    rng.choice([15, 20, 30, 45, 60]),
                    "published",
                    None,
                    created_at,
                    created_at,
                )
            )

            chosen = rng.sample(ingredient_ids, k=lines_per_recipe)
            for iid in chosen:
                unit_id = _compatible_unit_for_ingredient(rng, iid)
                line_rows.append(
                    (
                        recipe_id,
                        iid,
                        unit_id,
                        _recipe_quantity(rng, unit_id),
                        None,
                    )
                )

        produced_recipes += chunk
        yield recipe_rows, line_rows


def validate_dataset_integrity(dataset: FunctionalSeedDataset) -> list[str]:
    """Verify referential integrity, CHECK constraints, unit compatibility, and invariants.

    Returns a list of error strings (empty list means all checks passed).
    """
    errors: list[str] = []

    unit_map = {u["unit_id"]: u for u in dataset.units}
    tag_ids = {t["tag_id"] for t in dataset.dietary_tags}
    user_map = {u["user_id"]: u for u in dataset.users}
    ingredient_map = {i["ingredient_id"]: i for i in dataset.ingredients}
    pantry_map = {p["pantry_item_id"]: p for p in dataset.pantry_items}
    recipe_map = {r["recipe_id"]: r for r in dataset.recipes}
    list_map = {s["list_id"]: s for s in dataset.shopping_lists}
    event_map = {e["event_id"]: e for e in dataset.consumption_events}

    # Uniqueness checks
    if len({u["normalized_email"] for u in dataset.users}) != len(dataset.users):
        errors.append("Duplicate normalized_email in Users")
    if len({u["symbol"] for u in dataset.units}) != len(dataset.units):
        errors.append("Duplicate symbol in Units")
    if len({i["name"] for i in dataset.ingredients}) != len(dataset.ingredients):
        errors.append("Duplicate name in Ingredients")
    if len({p["user_id"] for p in dataset.user_preferences}) != len(dataset.users):
        errors.append("UserPreferences must be 1:1 with Users")

    # Users & Preferences checks
    for u in dataset.users:
        if not u["full_name"].strip() or len(u["full_name"]) > 60:
            errors.append(f"Invalid user full_name: {u['full_name']}")
        if not u["password_hash"].startswith("$argon2id$"):
            errors.append(f"User password_hash is not Argon2id: {u['normalized_email']}")
        if u["is_active"] not in (0, 1):
            errors.append(f"Invalid is_active: {u['normalized_email']}")
    for pref in dataset.user_preferences:
        if pref["user_id"] not in user_map:
            errors.append("Orphan UserPreferences row")
        if not (0 <= pref["expiry_alert_days"] <= 365):
            errors.append(f"Invalid expiry_alert_days: {pref['expiry_alert_days']}")

    # Ingredients checks
    for ing in dataset.ingredients:
        if ing["default_unit_id"] not in unit_map:
            errors.append(f"Ingredient {ing['name']} references missing unit")
        if ing["created_by"] is not None and ing["created_by"] not in user_map:
            errors.append(f"Ingredient {ing['name']} references missing creator")

    # PantryItems checks
    for lot in dataset.pantry_items:
        if lot["user_id"] not in user_map:
            errors.append(f"PantryItem {lot['pantry_item_id']} missing owner")
        if lot["ingredient_id"] not in ingredient_map:
            errors.append(f"PantryItem {lot['pantry_item_id']} missing ingredient")
        if lot["unit_id"] not in unit_map:
            errors.append(f"PantryItem {lot['pantry_item_id']} missing unit")
        else:
            ing = ingredient_map[lot["ingredient_id"]]
            if unit_map[lot["unit_id"]]["measurement_type"] != unit_map[ing["default_unit_id"]]["measurement_type"]:
                errors.append(f"PantryItem {lot['pantry_item_id']} incompatible unit dimension")
        if lot["initial_quantity"] <= Decimal("0"):
            errors.append(f"PantryItem {lot['pantry_item_id']} nonpositive initial_quantity")
        if not (Decimal("0") <= lot["remaining_quantity"] <= lot["initial_quantity"]):
            errors.append(f"PantryItem {lot['pantry_item_id']} remaining_quantity out of bounds")
        if not lot["storage_location"].strip():
            errors.append(f"PantryItem {lot['pantry_item_id']} blank storage_location")

    # Recipes & RecipeIngredients checks
    lines_by_recipe: dict[int, int] = defaultdict(int)
    seen_ri: set[tuple[int, int]] = set()
    for r in dataset.recipes:
        if r["author_id"] not in user_map:
            errors.append(f"Recipe {r['recipe_id']} missing author")
        if r["status"] == "published" and (not r["instructions"] or not r["instructions"].strip()):
            errors.append(f"Published recipe {r['recipe_id']} missing instructions")
        if r["base_servings"] <= 0:
            errors.append(f"Recipe {r['recipe_id']} nonpositive base_servings")
    for line in dataset.recipe_ingredients:
        key = (line["recipe_id"], line["ingredient_id"])
        if key in seen_ri:
            errors.append(f"Duplicate RecipeIngredients PK {key}")
        seen_ri.add(key)
        lines_by_recipe[line["recipe_id"]] += 1
        ing = ingredient_map[line["ingredient_id"]]
        if unit_map[line["unit_id"]]["measurement_type"] != unit_map[ing["default_unit_id"]]["measurement_type"]:
            errors.append(f"RecipeIngredient {key} incompatible unit")
        if line["required_quantity"] <= Decimal("0"):
            errors.append(f"RecipeIngredient {key} nonpositive quantity")
    for r in dataset.recipes:
        if r["status"] == "published" and lines_by_recipe[r["recipe_id"]] < 1:
            errors.append(f"Published recipe {r['recipe_id']} has no ingredient lines")

    # Tag junction checks
    seen_udt: set[tuple[uuid.UUID, int]] = set()
    for row in dataset.user_dietary_tags:
        key = (row["user_id"], row["tag_id"])
        if key in seen_udt or row["user_id"] not in user_map or row["tag_id"] not in tag_ids:
            errors.append(f"Invalid UserDietaryTags row {key}")
        seen_udt.add(key)

    seen_rdt: set[tuple[int, int]] = set()
    for row in dataset.recipe_dietary_tags:
        key = (row["recipe_id"], row["tag_id"])
        if key in seen_rdt or row["recipe_id"] not in recipe_map or row["tag_id"] not in tag_ids:
            errors.append(f"Invalid RecipeDietaryTags row {key}")
        seen_rdt.add(key)

    # ShoppingLists & ShoppingListItems checks
    seen_sli: set[tuple[int, int]] = set()
    seen_confirmed_lots: set[int] = set()
    for item in dataset.shopping_list_items:
        key = (item["list_id"], item["ingredient_id"])
        if key in seen_sli:
            errors.append(f"Duplicate ShoppingListItems PK {key}")
        seen_sli.add(key)
        slist = list_map.get(item["list_id"])
        if slist is None:
            errors.append(f"ShoppingListItem {key} missing list")
            continue
        ing = ingredient_map[item["ingredient_id"]]
        if unit_map[item["unit_id"]]["measurement_type"] != unit_map[ing["default_unit_id"]]["measurement_type"]:
            errors.append(f"ShoppingListItem {key} incompatible unit")
        if item["quantity"] <= Decimal("0"):
            errors.append(f"ShoppingListItem {key} nonpositive quantity")
        if item["purchased_pantry_item_id"] is not None:
            if item["is_purchased"] != 1:
                errors.append(f"ShoppingListItem {key} confirmed without is_purchased=1")
            lot_id = item["purchased_pantry_item_id"]
            if lot_id in seen_confirmed_lots:
                errors.append(f"Duplicate purchased_pantry_item_id {lot_id}")
            seen_confirmed_lots.add(lot_id)
            lot = pantry_map.get(lot_id)
            if lot is None or lot["user_id"] != slist["user_id"] or lot["ingredient_id"] != item["ingredient_id"]:
                errors.append(f"ShoppingListItem {key} linked lot owner/ingredient mismatch")
        source_id = item.get("source_recipe_id")
        if source_id is not None and source_id not in recipe_map:
            errors.append(f"ShoppingListItem {key} references missing source recipe {source_id}")

    # ConsumptionEvents & ConsumptionItems checks
    deductions_by_lot: dict[int, Decimal] = defaultdict(lambda: Decimal("0"))
    for ev in dataset.consumption_events:
        if ev["user_id"] not in user_map:
            errors.append(f"ConsumptionEvent {ev['event_id']} missing owner")
        if ev["event_type"] == "cooking":
            if ev["servings_cooked"] is None or ev["servings_cooked"] <= 0:
                errors.append(f"Cooking event {ev['event_id']} missing positive servings")
        else:
            if ev["servings_cooked"] is not None or ev["recipe_id"] is not None:
                errors.append(f"Direct event {ev['event_id']} must not have recipe or servings")

    seen_ci: set[tuple[int, int]] = set()
    for ci in dataset.consumption_items:
        key = (ci["event_id"], ci["pantry_item_id"])
        if key in seen_ci:
            errors.append(f"Duplicate ConsumptionItems PK {key}")
        seen_ci.add(key)
        ev = event_map.get(ci["event_id"])
        lot = pantry_map.get(ci["pantry_item_id"])
        if ev is None or lot is None:
            errors.append(f"ConsumptionItem {key} missing parent")
            continue
        if ev["user_id"] != lot["user_id"]:
            errors.append(f"ConsumptionItem {key} owner mismatch")
        if ci["quantity_deducted"] <= Decimal("0"):
            errors.append(f"ConsumptionItem {key} nonpositive deduction")
        deductions_by_lot[lot["pantry_item_id"]] += ci["quantity_deducted"]

    for lot_id, deducted in deductions_by_lot.items():
        lot = pantry_map[lot_id]
        if lot["remaining_quantity"] + deducted > lot["initial_quantity"]:
            errors.append(
                f"PantryItem {lot_id} remaining ({lot['remaining_quantity']}) + "
                f"deducted ({deducted}) exceeds initial ({lot['initial_quantity']})"
            )

    return errors


def reset_seeded_tables(connection, *, upload_dir=None) -> None:
    """Clear transactional/seeded tables in reverse FK order while keeping reference data.

    Feed posts are created at runtime, not seeded, but they belong to the users
    removed here, so they are cleared too and their photo files are deleted once
    the reset has been committed.
    """
    optional_tables_in_delete_order = (
        "FeedPostBookmarks",
        "SavedRecipes",
        "UserFollows",
        "IngredientAllergens",
        "IngredientDietaryTags",
    )
    baseline_tables_in_delete_order = (
        "ConsumptionItems",
        "ConsumptionEvents",
        "ShoppingListItems",
        "ShoppingLists",
        "RecipeDietaryTags",
        "UserDietaryTags",
        "RecipeIngredients",
        "Recipes",
        "PantryItems",
        "UserPreferences",
    )
    with connection.cursor() as cursor:
        cursor.execute("SELECT storage_key FROM FeedPostImages")
        image_keys = [str(row["storage_key"]) for row in cursor.fetchall()]
        cursor.execute("DELETE FROM FeedPosts")
        cursor.execute("SHOW TABLES")
        existing_tables = {
            str(next(iter(row.values()))).lower()
            for row in cursor.fetchall()
            if isinstance(row, dict) and row
        }
        for table in optional_tables_in_delete_order:
            if table.lower() in existing_tables:
                cursor.execute(f"DELETE FROM {table}")
        for table in baseline_tables_in_delete_order:
            cursor.execute(f"DELETE FROM {table}")
        cursor.execute("UPDATE Ingredients SET created_by = NULL")
        cursor.execute("DELETE FROM Ingredients WHERE ingredient_id > 25")
        cursor.execute("DELETE FROM DietaryTags WHERE tag_id > 6")
        cursor.execute("DELETE FROM Users")
    connection.commit()
    remove_images(feed_upload_dir(upload_dir), image_keys)


def load_functional_dataset(
    connection,
    dataset: FunctionalSeedDataset,
    *,
    reset: bool = False,
) -> dict[str, int]:
    """Load the generated functional dataset into MySQL using parameterized SQL."""
    integrity_errors = validate_dataset_integrity(dataset)
    if integrity_errors:
        raise ValueError(
            "Refusing to load invalid dataset: " + "; ".join(integrity_errors[:5])
        )

    if reset:
        reset_seeded_tables(connection)

    try:
        with connection.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO Units (unit_id, symbol, full_name, measurement_type, base_multiplier)
                VALUES (%s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    symbol = VALUES(symbol),
                    full_name = VALUES(full_name)
                """,
                [
                    (
                        u["unit_id"],
                        u["symbol"],
                        u["full_name"],
                        u["measurement_type"],
                        u["base_multiplier"],
                    )
                    for u in dataset.units
                ],
            )
            cursor.execute("SHOW COLUMNS FROM DietaryTags LIKE 'slug'")
            has_tag_slug = cursor.fetchone() is not None
            if has_tag_slug:
                cursor.executemany(
                    """
                    INSERT INTO DietaryTags (tag_id, name, slug)
                    VALUES (%s, %s, %s)
                    ON DUPLICATE KEY UPDATE name = VALUES(name), slug = VALUES(slug)
                    """,
                    [
                        (
                            t["tag_id"],
                            t["name"],
                            t["name"].strip().lower().replace(" ", "-"),
                        )
                        for t in dataset.dietary_tags
                    ],
                )
            else:
                cursor.executemany(
                    """
                    INSERT INTO DietaryTags (tag_id, name)
                    VALUES (%s, %s)
                    ON DUPLICATE KEY UPDATE name = VALUES(name)
                    """,
                    [(t["tag_id"], t["name"]) for t in dataset.dietary_tags],
                )
            cursor.executemany(
                """
                INSERT INTO Users (
                    user_id, full_name, normalized_email, password_hash,
                    role, is_active, token_version, created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                [
                    (
                        u["user_id_bytes"],
                        u["full_name"],
                        u["normalized_email"],
                        u["password_hash"],
                        u["role"],
                        u["is_active"],
                        u["token_version"],
                        u["created_at"],
                        u["updated_at"],
                    )
                    for u in dataset.users
                ],
            )
            cursor.executemany(
                """
                INSERT INTO UserPreferences (
                    user_id, expiry_alert_days, preferred_sort_order, updated_at
                )
                VALUES (%s, %s, %s, %s)
                """,
                [
                    (
                        p["user_id_bytes"],
                        p["expiry_alert_days"],
                        p["preferred_sort_order"],
                        p["updated_at"],
                    )
                    for p in dataset.user_preferences
                ],
            )
            cursor.executemany(
                """
                INSERT INTO Ingredients (
                    ingredient_id, name, category, default_unit_id, created_by
                )
                VALUES (%s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    category = VALUES(category),
                    default_unit_id = VALUES(default_unit_id)
                """,
                [
                    (
                        i["ingredient_id"],
                        i["name"],
                        i["category"],
                        i["default_unit_id"],
                        i["created_by_bytes"],
                    )
                    for i in dataset.ingredients
                ],
            )
            cursor.executemany(
                """
                INSERT INTO UserDietaryTags (user_id, tag_id)
                VALUES (%s, %s)
                """,
                [(row["user_id_bytes"], row["tag_id"]) for row in dataset.user_dietary_tags],
            )
            cursor.executemany(
                """
                INSERT INTO Recipes (
                    recipe_id, author_id, title, instructions, base_servings,
                    prep_time_in_minutes, status, moderation_reason, created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                [
                    (
                        r["recipe_id"],
                        r["author_id_bytes"],
                        r["title"],
                        r["instructions"],
                        r["base_servings"],
                        r["prep_time_in_minutes"],
                        r["status"],
                        r["moderation_reason"],
                        r["created_at"],
                        r["updated_at"],
                    )
                    for r in dataset.recipes
                ],
            )
            cursor.executemany(
                """
                INSERT INTO RecipeIngredients (
                    recipe_id, ingredient_id, unit_id, required_quantity, preparation_note
                )
                VALUES (%s, %s, %s, %s, %s)
                """,
                [
                    (
                        ri["recipe_id"],
                        ri["ingredient_id"],
                        ri["unit_id"],
                        ri["required_quantity"],
                        ri["preparation_note"],
                    )
                    for ri in dataset.recipe_ingredients
                ],
            )
            cursor.executemany(
                """
                INSERT INTO RecipeDietaryTags (recipe_id, tag_id)
                VALUES (%s, %s)
                """,
                [(row["recipe_id"], row["tag_id"]) for row in dataset.recipe_dietary_tags],
            )
            cursor.executemany(
                """
                INSERT INTO PantryItems (
                    pantry_item_id, user_id, ingredient_id, unit_id,
                    initial_quantity, remaining_quantity, storage_location,
                    expiration_date, created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                [
                    (
                        p["pantry_item_id"],
                        p["user_id_bytes"],
                        p["ingredient_id"],
                        p["unit_id"],
                        p["initial_quantity"],
                        p["remaining_quantity"],
                        p["storage_location"],
                        p["expiration_date"],
                        p["created_at"],
                        p["updated_at"],
                    )
                    for p in dataset.pantry_items
                ],
            )
            cursor.executemany(
                """
                INSERT INTO ShoppingLists (
                    list_id, user_id, title, status, created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                [
                    (
                        s["list_id"],
                        s["user_id_bytes"],
                        s["title"],
                        s["status"],
                        s["created_at"],
                        s["updated_at"],
                    )
                    for s in dataset.shopping_lists
                ],
            )
            cursor.executemany(
                """
                INSERT INTO ShoppingListItems (
                    list_id, ingredient_id, unit_id, quantity,
                    is_purchased, purchased_pantry_item_id,
                    source_recipe_id, created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                [
                    (
                        item["list_id"],
                        item["ingredient_id"],
                        item["unit_id"],
                        item["quantity"],
                        item["is_purchased"],
                        item["purchased_pantry_item_id"],
                        item["source_recipe_id"],
                        item["created_at"],
                        item["updated_at"],
                    )
                    for item in dataset.shopping_list_items
                ],
            )
            cursor.executemany(
                """
                INSERT INTO ConsumptionEvents (
                    event_id, user_id, recipe_id, event_type, servings_cooked, consumed_at
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                [
                    (
                        ev["event_id"],
                        ev["user_id_bytes"],
                        ev["recipe_id"],
                        ev["event_type"],
                        ev["servings_cooked"],
                        ev["consumed_at"],
                    )
                    for ev in dataset.consumption_events
                ],
            )
            cursor.executemany(
                """
                INSERT INTO ConsumptionItems (event_id, pantry_item_id, quantity_deducted)
                VALUES (%s, %s, %s)
                """,
                [
                    (
                        ci["event_id"],
                        ci["pantry_item_id"],
                        ci["quantity_deducted"],
                    )
                    for ci in dataset.consumption_items
                ],
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise

    return dataset.counts()


def load_pantry_benchmark(
    connection,
    *,
    seed: int = DEFAULT_SEED,
    reference_date: date = DEFAULT_REFERENCE_DATE,
    total_rows: int = 100_000,
    batch_size: int = 5_000,
) -> int:
    """Insert 100,000 deterministic PantryItems rows for NFR-04 benchmarking."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT user_id FROM Users WHERE role = 'member' AND is_active = 1 ORDER BY normalized_email ASC"
        )
        rows = cursor.fetchall()
    if not rows:
        raise RuntimeError(
            "No active member users found. Run `python manage.py seed functional` first."
        )
    user_ids = [uuid.UUID(bytes=bytes(r["user_id"])) for r in rows]

    inserted = 0
    for batch in iter_pantry_benchmark_batches(
        user_ids,
        seed=seed,
        reference_date=reference_date,
        total_rows=total_rows,
        batch_size=batch_size,
    ):
        try:
            with connection.cursor() as cursor:
                cursor.executemany(
                    """
                    INSERT INTO PantryItems (
                        user_id, ingredient_id, unit_id,
                        initial_quantity, remaining_quantity,
                        storage_location, expiration_date, created_at, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    batch,
                )
            connection.commit()
            inserted += len(batch)
        except Exception:
            connection.rollback()
            raise
    return inserted


def load_recipe_benchmark(
    connection,
    *,
    seed: int = DEFAULT_SEED,
    reference_date: date = DEFAULT_REFERENCE_DATE,
    total_lines: int = 50_000,
    lines_per_recipe: int = 10,
) -> tuple[int, int]:
    """Insert 50,000 deterministic RecipeIngredients lines for NFR-05 benchmarking."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT user_id FROM Users WHERE role = 'member' AND is_active = 1 ORDER BY normalized_email ASC"
        )
        rows = cursor.fetchall()
        cursor.execute("SELECT COALESCE(MAX(recipe_id), 0) AS max_id FROM Recipes")
        max_id = int((cursor.fetchone() or {}).get("max_id", 0))
    if not rows:
        raise RuntimeError(
            "No active member users found. Run `python manage.py seed functional` first."
        )
    author_ids = [uuid.UUID(bytes=bytes(r["user_id"])) for r in rows]
    start_id = max(1001, max_id + 1)

    recipes_inserted = 0
    lines_inserted = 0
    for recipe_rows, line_rows in iter_recipe_benchmark_batches(
        author_ids,
        seed=seed,
        reference_date=reference_date,
        total_lines=total_lines,
        lines_per_recipe=lines_per_recipe,
        start_recipe_id=start_id,
    ):
        try:
            with connection.cursor() as cursor:
                cursor.executemany(
                    """
                    INSERT INTO Recipes (
                        recipe_id, author_id, title, instructions, base_servings,
                        prep_time_in_minutes, status, moderation_reason, created_at, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    recipe_rows,
                )
                cursor.executemany(
                    """
                    INSERT INTO RecipeIngredients (
                        recipe_id, ingredient_id, unit_id, required_quantity, preparation_note
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    line_rows,
                )
            connection.commit()
            recipes_inserted += len(recipe_rows)
            lines_inserted += len(line_rows)
        except Exception:
            connection.rollback()
            raise
    return recipes_inserted, lines_inserted


def load_extended_dataset(connection) -> dict[str, int]:
    """Populate idempotent 1NF allergen/dietary links, follows, saves, and bookmarks."""
    allergen_rules: dict[str, tuple[tuple[str, str], ...]] = {
        "flour": (("gluten", "contains"),),
        "wheat": (("gluten", "contains"),),
        "pasta": (("gluten", "contains"),),
        "bread": (("gluten", "contains"),),
        "barley": (("gluten", "contains"),),
        "couscous": (("gluten", "contains"),),
        "oats": (("gluten", "may_contain"),),
        "milk": (("dairy", "contains"),),
        "butter": (("dairy", "contains"),),
        "yogurt": (("dairy", "contains"),),
        "cheese": (("dairy", "contains"),),
        "cream": (("dairy", "contains"),),
        "kefir": (("dairy", "contains"),),
        "egg": (("eggs", "contains"),),
        "peanut": (("peanuts", "contains"),),
        "almond": (("tree-nuts", "contains"),),
        "walnut": (("tree-nuts", "contains"),),
        "cashew": (("tree-nuts", "contains"),),
        "hazelnut": (("tree-nuts", "contains"),),
        "soy": (("soy", "contains"),),
        "tofu": (("soy", "contains"),),
        "salmon": (("fish", "contains"),),
        "sardine": (("fish", "contains"),),
        "tuna": (("fish", "contains"),),
        "shrimp": (("shellfish", "contains"),),
        "sesame": (("sesame", "contains"),),
        "tahini": (("sesame", "contains"),),
    }

    counts = {
        "IngredientAllergens": 0,
        "IngredientDietaryTags": 0,
        "UserFollows": 0,
        "SavedRecipes": 0,
        "FeedPostBookmarks": 0,
    }
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT allergen_id, slug FROM Allergens")
            allergen_by_slug = {str(r["slug"]): int(r["allergen_id"]) for r in cursor.fetchall()}
            cursor.execute("SELECT tag_id, name FROM DietaryTags")
            tag_by_name = {str(r["name"]): int(r["tag_id"]) for r in cursor.fetchall()}
            cursor.execute("SELECT ingredient_id, name FROM Ingredients")
            ingredients = [(int(r["ingredient_id"]), str(r["name"])) for r in cursor.fetchall()]

            allergen_rows: list[tuple[int, int, str]] = []
            diet_rows: list[tuple[int, int]] = []
            for ing_id, ing_name in ingredients:
                lower = ing_name.lower()
                matched_allergens: set[str] = set()
                for keyword, entries in allergen_rules.items():
                    if keyword in lower:
                        for slug, rel in entries:
                            aid = allergen_by_slug.get(slug)
                            if aid is not None:
                                allergen_rows.append((ing_id, aid, rel))
                                matched_allergens.add(slug)

                is_meat = any(k in lower for k in ("chicken", "beef", "lamb", "turkey", "sausage"))
                is_fish = bool(matched_allergens & {"fish", "shellfish"})
                is_animal = is_meat or is_fish or bool(matched_allergens & {"dairy", "eggs"}) or "honey" in lower
                if not is_animal and "Vegan" in tag_by_name:
                    diet_rows.append((ing_id, tag_by_name["Vegan"]))
                if not is_meat and not is_fish and "Vegetarian" in tag_by_name:
                    diet_rows.append((ing_id, tag_by_name["Vegetarian"]))
                if "gluten" not in matched_allergens and "Gluten-Free" in tag_by_name:
                    diet_rows.append((ing_id, tag_by_name["Gluten-Free"]))
                if "dairy" not in matched_allergens and "Dairy-Free" in tag_by_name:
                    diet_rows.append((ing_id, tag_by_name["Dairy-Free"]))
                if not (matched_allergens & {"peanuts", "tree-nuts"}) and "Nut-Free" in tag_by_name:
                    diet_rows.append((ing_id, tag_by_name["Nut-Free"]))
                if "eggs" not in matched_allergens and "Egg-Free" in tag_by_name:
                    diet_rows.append((ing_id, tag_by_name["Egg-Free"]))

            if allergen_rows:
                cursor.executemany(
                    """
                    INSERT IGNORE INTO IngredientAllergens (ingredient_id, allergen_id, relation_type)
                    VALUES (%s, %s, %s)
                    """,
                    allergen_rows,
                )
                counts["IngredientAllergens"] = cursor.rowcount
            if diet_rows:
                cursor.executemany(
                    """
                    INSERT IGNORE INTO IngredientDietaryTags (ingredient_id, tag_id)
                    VALUES (%s, %s)
                    """,
                    diet_rows,
                )
                counts["IngredientDietaryTags"] = cursor.rowcount

            cursor.execute(
                "SELECT user_id FROM Users WHERE role = 'member' AND is_active = 1 ORDER BY normalized_email ASC LIMIT 10"
            )
            users = [bytes(r["user_id"]) for r in cursor.fetchall()]
            cursor.execute(
                "SELECT recipe_id FROM Recipes WHERE status = 'published' ORDER BY recipe_id ASC LIMIT 10"
            )
            recipes = [int(r["recipe_id"]) for r in cursor.fetchall()]
            cursor.execute(
                "SELECT post_id FROM FeedPosts WHERE status = 'active' AND visibility = 'public' ORDER BY post_id ASC LIMIT 5"
            )
            posts = [int(r["post_id"]) for r in cursor.fetchall()]

            if len(users) >= 4:
                follows = [(users[0], users[1]), (users[0], users[2]), (users[1], users[0]), (users[1], users[2])]
                cursor.executemany(
                    "INSERT IGNORE INTO UserFollows (follower_id, followee_id) VALUES (%s, %s)",
                    follows,
                )
                counts["UserFollows"] = cursor.rowcount
            if users and recipes:
                saves = [(users[0], r_id, posts[0] if posts and idx == 0 else None) for idx, r_id in enumerate(recipes[:4])]
                cursor.executemany(
                    "INSERT IGNORE INTO SavedRecipes (user_id, recipe_id, source_post_id) VALUES (%s, %s, %s)",
                    saves,
                )
                counts["SavedRecipes"] = cursor.rowcount
            if len(users) >= 2 and posts:
                bookmarks = [(users[0], p_id) for p_id in posts] + [(users[1], p_id) for p_id in posts[:1]]
                cursor.executemany(
                    "INSERT IGNORE INTO FeedPostBookmarks (user_id, post_id) VALUES (%s, %s)",
                    bookmarks,
                )
                counts["FeedPostBookmarks"] = cursor.rowcount
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return counts

"""Use-case service for owner-scoped pantry-lot CRUD and inventory summaries (FR-05, FR-06, WBS-4.2, WBS-4.3)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import math
from typing import Callable
import uuid

from smart_pantry.core.database import get_db, transaction
from smart_pantry.core.errors import ConflictError, NotFoundError, ValidationError
from smart_pantry.models.pantry import (
    LOT_STATUSES,
    IngredientInventoryTotal,
    InventoryStatusCounts,
    PantryLot,
    PantryLotCommand,
    SplitLotCommand,
    format_quantity,
)
from smart_pantry.repositories.catalog_repository import IngredientRepository, UnitRepository
from smart_pantry.repositories.pantry_repository import PANTRY_SORT_CLAUSES, PantryRepository


@dataclass(frozen=True)
class PantryListPage:
    lots: list[PantryLot]
    total: int
    page: int
    per_page: int
    total_pages: int
    query: str
    ingredient_id: int | None
    location: str
    status: str
    sort: str
    locations: list[str]
    expiry_alert_days: int


@dataclass(frozen=True)
class PantryInventorySummary:
    """Combined inventory read model for FR-06 (Q-01) and pantry screens."""

    page_result: PantryListPage
    status_counts: InventoryStatusCounts
    ingredient_totals: list[IngredientInventoryTotal]
    reference_date: date
    expiry_alert_days: int

    def to_dict(self) -> dict[str, object]:
        return {
            "lots": [lot.to_dict() for lot in self.page_result.lots],
            "total": self.page_result.total,
            "page": self.page_result.page,
            "per_page": self.page_result.per_page,
            "total_pages": self.page_result.total_pages,
            "locations": self.page_result.locations,
            "expiry_alert_days": self.expiry_alert_days,
            "reference_date": self.reference_date.isoformat(),
            "status_counts": self.status_counts.to_dict(),
            "ingredient_totals": [item.to_dict() for item in self.ingredient_totals],
        }


class PantryService:
    """Owner-scoped pantry lot lifecycle service."""

    def __init__(
        self,
        *,
        pantry_repo: PantryRepository | None = None,
        ingredient_repo: IngredientRepository | None = None,
        unit_repo: UnitRepository | None = None,
        connection_provider: Callable[[], object] | None = None,
        date_provider: Callable[[], date] | None = None,
    ) -> None:
        self.pantry_repo = pantry_repo or PantryRepository()
        self.ingredient_repo = ingredient_repo or IngredientRepository()
        self.unit_repo = unit_repo or UnitRepository()
        self._connection_provider = connection_provider or get_db
        self._date_provider = date_provider or date.today

    def _conn(self):
        return self._connection_provider()

    def _validate_ingredient_and_unit(self, conn, ingredient_id: int, unit_id: int) -> None:
        ingredient = self.ingredient_repo.get(conn, ingredient_id)
        if ingredient is None:
            raise ValidationError(
                "The selected ingredient does not exist.",
                field_errors={"ingredient_id": "Choose an existing canonical ingredient."},
            )
        unit = self.unit_repo.get(conn, unit_id)
        if unit is None:
            raise ValidationError(
                "The selected unit does not exist.",
                field_errors={"unit_id": "Choose an existing measurement unit."},
            )
        if ingredient.measurement_type and unit.measurement_type != ingredient.measurement_type:
            raise ValidationError(
                f"Unit '{unit.symbol}' ({unit.measurement_type}) is incompatible with "
                f"'{ingredient.name}' ({ingredient.measurement_type}).",
                field_errors={
                    "unit_id": (
                        f"Choose a {ingredient.measurement_type} unit compatible with {ingredient.name}."
                    )
                },
            )

    def list_lots(
        self,
        user_id: uuid.UUID,
        *,
        ingredient_id: int | None = None,
        query: str | None = None,
        location: str | None = None,
        status: str | None = None,
        sort: str = "expiry_asc",
        page: int = 1,
        per_page: int = 25,
        reference_date: date | None = None,
    ) -> PantryListPage:
        conn = self._conn()
        today = reference_date or self._date_provider()
        alert_days = self.pantry_repo.get_user_expiry_alert_days(conn, user_id)

        cleaned_query = (query or "").strip()
        cleaned_location = (location or "").strip()
        cleaned_status = (status or "").strip().lower()
        if cleaned_status and cleaned_status not in LOT_STATUSES:
            cleaned_status = ""
        safe_sort = sort if sort in PANTRY_SORT_CLAUSES else "expiry_asc"
        safe_page = max(1, int(page))
        safe_per_page = max(1, min(100, int(per_page)))

        lots, total = self.pantry_repo.list_for_user(
            conn,
            user_id,
            ingredient_id=ingredient_id,
            query=cleaned_query or None,
            location=cleaned_location or None,
            status=cleaned_status or None,
            sort=safe_sort,
            reference_date=today,
            expiry_alert_days=alert_days,
            page=safe_page,
            per_page=safe_per_page,
        )
        locations = self.pantry_repo.list_locations_for_user(conn, user_id)
        total_pages = max(1, math.ceil(total / safe_per_page)) if total else 1

        return PantryListPage(
            lots=lots,
            total=total,
            page=safe_page,
            per_page=safe_per_page,
            total_pages=total_pages,
            query=cleaned_query,
            ingredient_id=ingredient_id,
            location=cleaned_location,
            status=cleaned_status,
            sort=safe_sort,
            locations=locations,
            expiry_alert_days=alert_days,
        )

    def inventory_summary(
        self,
        user_id: uuid.UUID,
        *,
        ingredient_id: int | None = None,
        query: str | None = None,
        location: str | None = None,
        status: str | None = None,
        sort: str = "expiry_asc",
        page: int = 1,
        per_page: int = 25,
        reference_date: date | None = None,
    ) -> PantryInventorySummary:
        """Return paginated lots, status counts, and compatible-unit totals (FR-06, Q-01)."""
        conn = self._conn()
        today = reference_date or self._date_provider()
        alert_days = self.pantry_repo.get_user_expiry_alert_days(conn, user_id)

        cleaned_query = (query or "").strip()
        cleaned_location = (location or "").strip()
        cleaned_status = (status or "").strip().lower()
        if cleaned_status and cleaned_status not in LOT_STATUSES:
            cleaned_status = ""
        safe_sort = sort if sort in PANTRY_SORT_CLAUSES else "expiry_asc"
        safe_page = max(1, int(page))
        safe_per_page = max(1, min(100, int(per_page)))

        lots, total = self.pantry_repo.list_for_user(
            conn,
            user_id,
            ingredient_id=ingredient_id,
            query=cleaned_query or None,
            location=cleaned_location or None,
            status=cleaned_status or None,
            sort=safe_sort,
            reference_date=today,
            expiry_alert_days=alert_days,
            page=safe_page,
            per_page=safe_per_page,
        )
        locations = self.pantry_repo.list_locations_for_user(conn, user_id)
        status_counts = self.pantry_repo.get_status_counts(
            conn,
            user_id,
            ingredient_id=ingredient_id,
            query=cleaned_query or None,
            location=cleaned_location or None,
            reference_date=today,
            expiry_alert_days=alert_days,
        )
        ingredient_totals = self.pantry_repo.aggregate_usable_inventory(
            conn,
            user_id,
            ingredient_id=ingredient_id,
            query=cleaned_query or None,
            location=cleaned_location or None,
            status=cleaned_status or None,
            reference_date=today,
            expiry_alert_days=alert_days,
        )
        total_pages = max(1, math.ceil(total / safe_per_page)) if total else 1
        page_result = PantryListPage(
            lots=lots,
            total=total,
            page=safe_page,
            per_page=safe_per_page,
            total_pages=total_pages,
            query=cleaned_query,
            ingredient_id=ingredient_id,
            location=cleaned_location,
            status=cleaned_status,
            sort=safe_sort,
            locations=locations,
            expiry_alert_days=alert_days,
        )
        return PantryInventorySummary(
            page_result=page_result,
            status_counts=status_counts,
            ingredient_totals=ingredient_totals,
            reference_date=today,
            expiry_alert_days=alert_days,
        )

    def get_lot(
        self,
        user_id: uuid.UUID,
        pantry_item_id: int,
        *,
        reference_date: date | None = None,
    ) -> PantryLot:
        conn = self._conn()
        today = reference_date or self._date_provider()
        alert_days = self.pantry_repo.get_user_expiry_alert_days(conn, user_id)
        lot = self.pantry_repo.get_owned(
            conn,
            user_id,
            pantry_item_id,
            reference_date=today,
            expiry_alert_days=alert_days,
        )
        if lot is None:
            raise NotFoundError("Pantry lot not found.")
        return lot

    def add_lot(
        self,
        user_id: uuid.UUID,
        command: PantryLotCommand,
        *,
        reference_date: date | None = None,
    ) -> PantryLot:
        today = reference_date or self._date_provider()
        with transaction(self._conn()) as conn:
            self._validate_ingredient_and_unit(conn, command.ingredient_id, command.unit_id)
            alert_days = self.pantry_repo.get_user_expiry_alert_days(conn, user_id)
            return self.pantry_repo.create_lot(
                conn,
                user_id,
                command,
                reference_date=today,
                expiry_alert_days=alert_days,
            )

    def edit_lot(
        self,
        user_id: uuid.UUID,
        pantry_item_id: int,
        command: PantryLotCommand,
        *,
        reference_date: date | None = None,
    ) -> PantryLot:
        today = reference_date or self._date_provider()
        with transaction(self._conn()) as conn:
            alert_days = self.pantry_repo.get_user_expiry_alert_days(conn, user_id)
            existing = self.pantry_repo.get_owned(
                conn,
                user_id,
                pantry_item_id,
                reference_date=today,
                expiry_alert_days=alert_days,
            )
            if existing is None:
                raise NotFoundError("Pantry lot not found.")

            protection = self.pantry_repo.get_lot_protection_state(
                conn, user_id, pantry_item_id
            )
            if protection.is_referenced and (
                command.ingredient_id != existing.ingredient_id
                or command.unit_id != existing.unit_id
            ):
                raise ConflictError(
                    "Ingredient and unit cannot be changed once a lot has recorded consumption deductions or a confirmed purchase link.",
                    field_errors={
                        "unit_id": "Ingredient and unit are locked for referenced pantry lots."
                    },
                )

            self._validate_ingredient_and_unit(conn, command.ingredient_id, command.unit_id)

            if protection.total_deducted > Decimal("0"):
                capacity_after_edit = command.initial_quantity - command.remaining_quantity
                if capacity_after_edit < protection.total_deducted:
                    raise ConflictError(
                        "Adjusted quantities must leave enough capacity to restore recorded consumption deductions "
                        f"({format_quantity(protection.total_deducted)} {existing.unit_symbol}).",
                        field_errors={
                            "remaining_quantity": (
                                "Initial minus remaining quantity must be at least "
                                f"{format_quantity(protection.total_deducted)} {existing.unit_symbol}."
                            )
                        },
                    )

            updated = self.pantry_repo.update_owned(
                conn,
                user_id,
                pantry_item_id,
                command,
                reference_date=today,
                expiry_alert_days=alert_days,
            )
            if updated is None:
                raise NotFoundError("Pantry lot not found.")
            return updated

    def delete_lot(self, user_id: uuid.UUID, pantry_item_id: int) -> None:
        with transaction(self._conn()) as conn:
            existing = self.pantry_repo.get_owned(conn, user_id, pantry_item_id)
            if existing is None:
                raise NotFoundError("Pantry lot not found.")

            if existing.remaining_quantity > Decimal("0"):
                raise ConflictError(
                    "Only depleted pantry lots with zero remaining quantity can be deleted."
                )

            protection = self.pantry_repo.get_lot_protection_state(
                conn, user_id, pantry_item_id
            )
            if protection.consumption_ref_count > 0:
                raise ConflictError(
                    "This pantry lot is referenced by consumption history and cannot be deleted."
                )
            if protection.purchase_ref_count > 0:
                raise ConflictError(
                    "This pantry lot is linked to a confirmed shopping purchase and cannot be deleted."
                )

            deleted = self.pantry_repo.delete_owned(conn, user_id, pantry_item_id)
            if not deleted:
                raise NotFoundError("Pantry lot not found.")

    def split_lot(
        self,
        user_id: uuid.UUID,
        pantry_item_id: int,
        command: SplitLotCommand,
        *,
        reference_date: date | None = None,
    ) -> tuple[PantryLot, PantryLot]:
        """Split a portion of an owned pantry lot into a tracked child lot (008)."""
        today = reference_date or self._date_provider()
        with transaction(self._conn()) as conn:
            alert_days = self.pantry_repo.get_user_expiry_alert_days(conn, user_id)
            lot = self.pantry_repo.lock_owned(
                conn,
                user_id,
                pantry_item_id,
                reference_date=today,
                expiry_alert_days=alert_days,
            )
            if lot is None:
                raise NotFoundError("Pantry lot not found.")
            if lot.remaining_quantity <= Decimal("0"):
                raise ConflictError("Depleted pantry lots have no remaining stock to split.")
            if command.quantity >= lot.remaining_quantity:
                raise ValidationError(
                    f"Split quantity must be less than the current remaining quantity "
                    f"({format_quantity(lot.remaining_quantity)} {lot.unit_symbol}).",
                    field_errors={
                        "quantity": (
                            f"Enter less than {format_quantity(lot.remaining_quantity)} {lot.unit_symbol}."
                        )
                    },
                )
            return self.pantry_repo.split_owned_lot(
                conn,
                user_id,
                lot,
                command,
                reference_date=today,
                expiry_alert_days=alert_days,
            )

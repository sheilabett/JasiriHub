from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit
from app.db import get_db
from app.deps import ANY_ROLE, WRITERS, AuthContext, access
from app.errors import ApiError
from app.models import Product, ProductVariant, StockMovement
from app.pagination import PageParams, paginate
from app.types import Money

router = APIRouter(prefix="/api/v1/products", tags=["catalogue"])
Strict = ConfigDict(extra="forbid", str_strip_whitespace=True)
SERVICE = "catalogue"

PRODUCT_FIELDS = ["name", "description", "category", "meta_catalogue_item_id", "active"]
VARIANT_FIELDS = ["sku", "size", "colour", "style", "price", "active"]


# ---- schemas ---------------------------------------------------------------------------------
class ProductIn(BaseModel):
    model_config = Strict
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(None, max_length=2000)
    category: str | None = Field(None, max_length=100)
    meta_catalogue_item_id: str | None = Field(None, max_length=100)
    active: bool = True


class ProductPatch(BaseModel):
    model_config = Strict
    name: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = Field(None, max_length=2000)
    category: str | None = Field(None, max_length=100)
    meta_catalogue_item_id: str | None = Field(None, max_length=100)
    active: bool | None = None


class VariantIn(BaseModel):
    model_config = Strict
    sku: str | None = Field(None, min_length=1, max_length=64)
    size: str | None = Field(None, max_length=30)
    colour: str | None = Field(None, max_length=50)
    style: str | None = Field(None, max_length=50)
    price: Money
    initial_stock: int = Field(0, ge=0, le=1_000_000)
    active: bool = True


class VariantPatch(BaseModel):
    model_config = Strict
    sku: str | None = Field(None, min_length=1, max_length=64)
    size: str | None = Field(None, max_length=30)
    colour: str | None = Field(None, max_length=50)
    style: str | None = Field(None, max_length=50)
    price: Money | None = None
    active: bool | None = None


class StockAdjustment(BaseModel):
    model_config = Strict
    delta: int = Field(ge=-1_000_000, le=1_000_000)
    reason: Literal["restock", "adjustment", "return", "damage"]
    note: str | None = Field(None, max_length=500)


# ---- helpers ---------------------------------------------------------------------------------
def _variant_out(v: ProductVariant) -> dict:
    return {
        "id": v.id,
        "product_id": v.product_id,
        **audit.snapshot(v, VARIANT_FIELDS),
        "stock_qty": v.stock_qty,
        "reserved_qty": v.reserved_qty,
        "available_qty": v.stock_qty - v.reserved_qty,
    }


def _product_out(p: Product, variants: list[ProductVariant]) -> dict:
    return {
        "id": p.id,
        **audit.snapshot(p, PRODUCT_FIELDS),
        "created_at": p.created_at,
        "variants": [_variant_out(v) for v in variants],
    }


def _variants_of(db: Session, ctx: AuthContext, product_ids: list[str]) -> dict[str, list[ProductVariant]]:
    grouped: dict[str, list[ProductVariant]] = {pid: [] for pid in product_ids}
    if product_ids:
        rows = db.scalars(
            select(ProductVariant)
            .where(ProductVariant.tenant_id == ctx.tenant.id, ProductVariant.product_id.in_(product_ids))
            .order_by(ProductVariant.size, ProductVariant.colour)
        )
        for v in rows:
            grouped[v.product_id].append(v)
    return grouped


def _product(db: Session, ctx: AuthContext, product_id: str) -> Product:
    p = db.scalar(select(Product).where(Product.id == product_id, Product.tenant_id == ctx.tenant.id))
    if p is None:
        raise ApiError(404, "Product not found.", "not_found")
    return p


def _variant(db: Session, ctx: AuthContext, product_id: str, variant_id: str) -> ProductVariant:
    v = db.scalar(
        select(ProductVariant).where(
            ProductVariant.id == variant_id,
            ProductVariant.product_id == product_id,
            ProductVariant.tenant_id == ctx.tenant.id,
        )
    )
    if v is None:
        raise ApiError(404, "Variant not found.", "not_found")
    return v


def _move_stock(
    db: Session, ctx: AuthContext, variant: ProductVariant, delta: int, reason: str, note: str | None
) -> None:
    """Change stock with a guarded atomic update and write the ledger row in the same transaction."""
    result = db.execute(
        update(ProductVariant)
        .where(
            ProductVariant.id == variant.id,
            ProductVariant.tenant_id == ctx.tenant.id,
            ProductVariant.stock_qty + delta >= ProductVariant.reserved_qty,
            ProductVariant.stock_qty + delta >= 0,
        )
        .values(stock_qty=ProductVariant.stock_qty + delta)
        .returning(ProductVariant.stock_qty)
    ).first()
    if result is None:
        raise ApiError(
            409, "Stock cannot go below zero or below the quantity already reserved.", "insufficient_stock"
        )
    db.add(
        StockMovement(
            tenant_id=ctx.tenant.id,
            variant_id=variant.id,
            delta=delta,
            quantity_after=result[0],
            reason=reason,
            actor_user_id=ctx.user.id,
            note=note,
        )
    )
    db.refresh(variant)


# ---- products --------------------------------------------------------------------------------
@router.get("")
def list_products(
    q: str | None = Query(None, max_length=100),
    category: str | None = Query(None, max_length=100),
    active: bool | None = Query(None),
    page: PageParams = Depends(),
    ctx: AuthContext = Depends(access(ANY_ROLE, SERVICE)),
    db: Session = Depends(get_db),
) -> dict:
    query = select(Product).where(Product.tenant_id == ctx.tenant.id)
    if q:
        query = query.where(Product.name.ilike(f"%{q.replace('%', '').replace('_', '')}%"))
    if category:
        query = query.where(Product.category == category)
    if active is not None:
        query = query.where(Product.active == active)
    rows, next_cursor = paginate(db, query, Product, page)
    variants = _variants_of(db, ctx, [p.id for p in rows])
    return {"items": [_product_out(p, variants[p.id]) for p in rows], "next_cursor": next_cursor}


@router.post("", status_code=201)
def create_product(
    body: ProductIn, ctx: AuthContext = Depends(access(WRITERS, SERVICE)), db: Session = Depends(get_db)
) -> dict:
    product = Product(tenant_id=ctx.tenant.id, **body.model_dump())
    db.add(product)
    db.flush()
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="product.create",
        entity_type="product",
        entity_id=product.id,
        after=audit.snapshot(product, PRODUCT_FIELDS),
    )
    db.commit()
    return _product_out(product, [])


@router.get("/{product_id}")
def get_product(
    product_id: str, ctx: AuthContext = Depends(access(ANY_ROLE, SERVICE)), db: Session = Depends(get_db)
) -> dict:
    product = _product(db, ctx, product_id)
    return _product_out(product, _variants_of(db, ctx, [product.id])[product.id])


@router.patch("/{product_id}")
def patch_product(
    product_id: str,
    body: ProductPatch,
    ctx: AuthContext = Depends(access(WRITERS, SERVICE)),
    db: Session = Depends(get_db),
) -> dict:
    product = _product(db, ctx, product_id)
    before = audit.snapshot(product, PRODUCT_FIELDS)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(product, key, value)
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="product.update",
        entity_type="product",
        entity_id=product.id,
        before=before,
        after=audit.snapshot(product, PRODUCT_FIELDS),
    )
    db.commit()
    return _product_out(product, _variants_of(db, ctx, [product.id])[product.id])


@router.delete("/{product_id}", status_code=204)
def deactivate_product(
    product_id: str, ctx: AuthContext = Depends(access(WRITERS, SERVICE)), db: Session = Depends(get_db)
) -> Response:
    """Products are never hard-deleted (order history keeps referencing them); this deactivates."""
    product = _product(db, ctx, product_id)
    before = audit.snapshot(product, PRODUCT_FIELDS)
    product.active = False
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="product.deactivate",
        entity_type="product",
        entity_id=product.id,
        before=before,
        after=audit.snapshot(product, PRODUCT_FIELDS),
    )
    db.commit()
    return Response(status_code=204)


# ---- variants and stock ----------------------------------------------------------------------
@router.post("/{product_id}/variants", status_code=201)
def create_variant(
    product_id: str,
    body: VariantIn,
    ctx: AuthContext = Depends(access(WRITERS, SERVICE)),
    db: Session = Depends(get_db),
) -> dict:
    _product(db, ctx, product_id)
    data = body.model_dump()
    initial = data.pop("initial_stock")
    variant = ProductVariant(
        tenant_id=ctx.tenant.id, product_id=product_id, stock_qty=0, reserved_qty=0, **data
    )
    db.add(variant)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ApiError(409, "That SKU is already used by another variant.", "sku_taken") from None
    if initial:
        _move_stock(db, ctx, variant, initial, "opening", "Opening stock")
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="variant.create",
        entity_type="variant",
        entity_id=variant.id,
        after={**audit.snapshot(variant, VARIANT_FIELDS), "opening_stock": initial},
    )
    db.commit()
    return _variant_out(variant)


@router.patch("/{product_id}/variants/{variant_id}")
def patch_variant(
    product_id: str,
    variant_id: str,
    body: VariantPatch,
    ctx: AuthContext = Depends(access(WRITERS, SERVICE)),
    db: Session = Depends(get_db),
) -> dict:
    variant = _variant(db, ctx, product_id, variant_id)
    before = audit.snapshot(variant, VARIANT_FIELDS)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(variant, key, value)
    price_changed = audit.snapshot(variant, VARIANT_FIELDS)["price"] != before["price"]
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="variant.price_change" if price_changed else "variant.update",
        entity_type="variant",
        entity_id=variant.id,
        before=before,
        after=audit.snapshot(variant, VARIANT_FIELDS),
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError(409, "That SKU is already used by another variant.", "sku_taken") from None
    return _variant_out(variant)


@router.post("/{product_id}/variants/{variant_id}/stock-adjustments", status_code=201)
def adjust_stock(
    product_id: str,
    variant_id: str,
    body: StockAdjustment,
    ctx: AuthContext = Depends(access(WRITERS, SERVICE)),
    db: Session = Depends(get_db),
) -> dict:
    if body.delta == 0:
        raise ApiError(422, "The change must not be zero.", "invalid_delta")
    variant = _variant(db, ctx, product_id, variant_id)
    before = variant.stock_qty
    _move_stock(db, ctx, variant, body.delta, body.reason, body.note)
    audit.record(
        db,
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="stock.adjust",
        entity_type="variant",
        entity_id=variant.id,
        before={"stock_qty": before},
        after={"stock_qty": variant.stock_qty, "reason": body.reason},
    )
    db.commit()
    return _variant_out(variant)


@router.get("/{product_id}/variants/{variant_id}/stock-movements")
def list_movements(
    product_id: str,
    variant_id: str,
    page: PageParams = Depends(),
    ctx: AuthContext = Depends(access(ANY_ROLE, SERVICE)),
    db: Session = Depends(get_db),
) -> dict:
    variant = _variant(db, ctx, product_id, variant_id)
    query = select(StockMovement).where(
        StockMovement.tenant_id == ctx.tenant.id, StockMovement.variant_id == variant.id
    )
    rows, next_cursor = paginate(db, query, StockMovement, page)
    return {
        "items": [
            {
                "id": m.id,
                "delta": m.delta,
                "quantity_after": m.quantity_after,
                "reason": m.reason,
                "note": m.note,
                "actor_user_id": m.actor_user_id,
                "created_at": m.created_at,
            }
            for m in rows
        ],
        "next_cursor": next_cursor,
    }

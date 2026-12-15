import base64
from datetime import datetime

from fastapi import Query
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.errors import ApiError


class PageParams:
    def __init__(
        self, limit: int = Query(25, ge=1, le=100), cursor: str | None = Query(None, max_length=200)
    ):
        self.limit = limit
        self.cursor = cursor


def _encode(created_at: datetime, row_id: str) -> str:
    return base64.urlsafe_b64encode(f"{created_at.isoformat()}|{row_id}".encode()).decode()


def _decode(cursor: str) -> tuple[datetime, str]:
    try:
        ts, row_id = base64.urlsafe_b64decode(cursor.encode()).decode().split("|", 1)
        return datetime.fromisoformat(ts), row_id
    except Exception:
        raise ApiError(400, "Invalid cursor.", "invalid_cursor") from None


def paginate(db: Session, query, model, params: PageParams) -> tuple[list, str | None]:
    """Keyset pagination, newest first, stable on (created_at, id)."""
    if params.cursor:
        ts, row_id = _decode(params.cursor)
        query = query.where(or_(model.created_at < ts, and_(model.created_at == ts, model.id < row_id)))
    rows = list(db.scalars(query.order_by(model.created_at.desc(), model.id.desc()).limit(params.limit + 1)))
    next_cursor = None
    if len(rows) > params.limit:
        rows = rows[: params.limit]
        next_cursor = _encode(rows[-1].created_at, rows[-1].id)
    return rows, next_cursor

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Enum, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Use PostgreSQL JSONB in production and standard JSON in SQLite tests.
JSONType = JSON().with_variant(JSONB(), "postgresql")


def make_enum(enum_cls: type[enum.Enum], *, name: str, length: int | None = None) -> Enum:
    """Create a portable SQLAlchemy Enum storing lowercase string values."""
    kwargs: dict[str, object] = {
        "name": name,
        "native_enum": False,
        "values_callable": lambda cls: [member.value for member in cls],
    }
    if length is not None:
        kwargs["length"] = length
    return Enum(enum_cls, **kwargs)


def utc_now() -> datetime:
    """Return timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Declarative base for all SQLAlchemy models."""


class UUIDPrimaryKeyMixin:
    """UUID primary key mixin."""

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )


class TimestampMixin:
    """Created and updated UTC timestamp columns."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )

from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, JSONType


class HospitalRoom(Base):
    """A public destination in one block of the hospital."""

    __tablename__ = "hospital_rooms"
    __table_args__ = (
        CheckConstraint("floor BETWEEN -2 AND 8", name="ck_hospital_room_floor"),
        CheckConstraint("block IN ('A', 'B', 'C', 'D')", name="ck_hospital_room_block"),
    )

    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    floor: Mapped[int] = mapped_column(Integer, nullable=False)
    block: Mapped[str] = mapped_column(String(1), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(24), nullable=False)
    department_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("departments.id", ondelete="SET NULL"), index=True
    )
    department_entry: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    aliases: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)

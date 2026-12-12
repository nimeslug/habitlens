"""Veritabanı tabloları (SQLAlchemy ORM modelleri)."""

import datetime as dt

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Kısıtlara (unique, foreign key...) tutarlı isimler verir; migration'ların
# her bilgisayarda aynı sonucu üretmesi için gerekli.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Habit(Base):
    """Kanonik alışkanlık. Kağıttaki adı aydan aya değişse de kimliği aynı kalır."""

    __tablename__ = "habits"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Month(Base):
    """Bir takip kağıdı = bir ay."""

    __tablename__ = "months"
    __table_args__ = (
        UniqueConstraint("year", "month"),
        CheckConstraint("month BETWEEN 1 AND 12", name="month_range"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    year: Mapped[int]
    month: Mapped[int]
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    days: Mapped[list["Day"]] = relationship(
        back_populates="month", cascade="all, delete-orphan", order_by="Day.date"
    )


class Day(Base):
    """Bir ayın bir günü.

    tracking:
      tracked   -> kağıt dolduruldu (boş hücre = yapılmadı)
      untracked -> bilinçli boşluk, ör. seyahat (boş hücre = bilgi yok)
      pending   -> o gün henüz gelmedi
    """

    __tablename__ = "days"
    __table_args__ = (
        CheckConstraint("tracking IN ('tracked', 'untracked', 'pending')", name="tracking_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    month_id: Mapped[int] = mapped_column(ForeignKey("months.id", ondelete="CASCADE"), index=True)
    date: Mapped[dt.date] = mapped_column(Date, unique=True)
    tracking: Mapped[str] = mapped_column(String(16), server_default="pending")
    untracked_reason: Mapped[str | None] = mapped_column(String(128))

    month: Mapped[Month] = relationship(back_populates="days")

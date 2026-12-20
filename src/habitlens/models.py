"""Veritabanı tabloları (SQLAlchemy ORM modelleri)."""

import datetime as dt

from pgvector.sqlalchemy import Vector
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
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from habitlens.domain.cnf import Clauses

EMBEDDING_DIM = 1024  # bge-m3'ün vektör boyutu; model değişirse migration da değişmeli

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

    rows: Mapped[list["SheetRow"]] = relationship(
        back_populates="month", cascade="all, delete-orphan", order_by="SheetRow.row_number"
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
        CheckConstraint(
            "written_total IS NULL OR written_total BETWEEN 0 AND 12", name="written_total_range"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    month_id: Mapped[int] = mapped_column(ForeignKey("months.id", ondelete="CASCADE"), index=True)
    date: Mapped[dt.date] = mapped_column(Date, unique=True)
    tracking: Mapped[str] = mapped_column(String(16), server_default="pending")
    untracked_reason: Mapped[str | None] = mapped_column(String(128))
    written_total: Mapped[int | None]  # kağıttaki Total Points (yazılmadıysa boş)

    month: Mapped[Month] = relationship(back_populates="days")

    sleep: Mapped["SleepRecord | None"] = relationship(
        back_populates="day", cascade="all, delete-orphan"
    )


class ProtocolDefinition(Base):
    """Kağıttaki bir satırın anlamı: alışkanlıklar üzerinde bir CNF formülü.

    Ör. "(HT) Coffee Care" = (herbal_tea VEYA coffee) VE care.
    Eşikli tanımlarda hedef de tutulur: "Over 2 liters of water" = water > 2.
    """

    __tablename__ = "protocol_definitions"
    __table_args__ = (
        CheckConstraint(
            "(target_op IS NULL) = (target_value IS NULL)", name="target_op_and_value_together"
        ),
        CheckConstraint("target_op IS NULL OR target_op IN ('<', '>')", name="target_op_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    target_op: Mapped[str | None] = mapped_column(String(1))
    target_value: Mapped[float | None]
    needs_confirmation: Mapped[bool] = mapped_column(server_default=text("false"))
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    terms: Mapped[list["DefinitionTerm"]] = relationship(
        back_populates="definition", cascade="all, delete-orphan"
    )

    aliases: Mapped[list["LabelAlias"]] = relationship(
        back_populates="definition", cascade="all, delete-orphan"
    )

    def clauses(self) -> Clauses:
        """Terimleri CNF biçimine çevirir: [{"herbal_tea", "coffee"}, {"care"}]."""
        grouped: dict[int, set[str]] = {}
        for term in self.terms:
            grouped.setdefault(term.clause_no, set()).add(term.habit.slug)
        return [grouped[number] for number in sorted(grouped)]


class DefinitionTerm(Base):
    """CNF'nin bir terimi. Aynı clause_no'daki terimler VEYA, farklı clause_no'lar VE."""

    __tablename__ = "definition_terms"

    definition_id: Mapped[int] = mapped_column(
        ForeignKey("protocol_definitions.id", ondelete="CASCADE"), primary_key=True
    )
    habit_id: Mapped[int] = mapped_column(ForeignKey("habits.id"), primary_key=True)
    clause_no: Mapped[int] = mapped_column(primary_key=True)

    definition: Mapped[ProtocolDefinition] = relationship(back_populates="terms")
    habit: Mapped[Habit] = relationship()


class LabelAlias(Base):
    """Kağıttaki bir etiketin normalleştirilmiş yazımı ve bağlı olduğu tanım.

    Ör. "workout" ve "exercise" -> exercise tanımı.
    """

    __tablename__ = "label_aliases"

    id: Mapped[int] = mapped_column(primary_key=True)
    alias: Mapped[str] = mapped_column(String(128), unique=True)
    definition_id: Mapped[int] = mapped_column(
        ForeignKey("protocol_definitions.id", ondelete="CASCADE"), index=True
    )

    definition: Mapped[ProtocolDefinition] = relationship(back_populates="aliases")


class SheetRow(Base):
    """Bir ayın kağıdındaki bir satır: elle yazılmış etiket ve anlamı (tanım)."""

    __tablename__ = "sheet_rows"
    __table_args__ = (
        UniqueConstraint("month_id", "row_number"),
        UniqueConstraint("month_id", "definition_id"),
        CheckConstraint("row_number BETWEEN 1 AND 12", name="row_number_range"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # month_id için ayrı index gerekmiyor: (month_id, row_number) unique index'i
    # month_id ile başladığı için "bu ayın satırları" sorgusunu zaten hızlandırıyor.
    month_id: Mapped[int] = mapped_column(ForeignKey("months.id", ondelete="CASCADE"))
    row_number: Mapped[int]
    raw_label: Mapped[str] = mapped_column(String(128))
    # None = etiket henüz bir tanıma bağlanmadı; kullanıcı onayı bekliyor
    definition_id: Mapped[int | None] = mapped_column(ForeignKey("protocol_definitions.id"))
    # "Bu ay bu satırı takip etmedim": False ise boş hücreler "yapılmadı" değil "bilgi yok"
    tracked: Mapped[bool] = mapped_column(server_default=text("true"))

    month: Mapped[Month] = relationship(back_populates="rows")
    definition: Mapped[ProtocolDefinition | None] = relationship()
    cells: Mapped[list["Cell"]] = relationship(back_populates="row", cascade="all, delete-orphan")


class Cell(Base):
    """Kağıttaki bir hücre: bir satırın bir günündeki işaret."""

    __tablename__ = "cells"
    __table_args__ = (
        UniqueConstraint("row_id", "day_id"),
        CheckConstraint("mark IN ('done', 'not_done', 'uncertain')", name="mark_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    row_id: Mapped[int] = mapped_column(ForeignKey("sheet_rows.id", ondelete="CASCADE"))
    day_id: Mapped[int] = mapped_column(ForeignKey("days.id", ondelete="CASCADE"), index=True)
    mark: Mapped[str] = mapped_column(String(16))

    row: Mapped[SheetRow] = relationship(back_populates="cells")
    day: Mapped[Day] = relationship()


class SleepRecord(Base):
    """Bir günün kağıdına yazılan uyku: (gün - 1) -> gün gecesi.

    Grafik 5-10 saat arasını gösterir. En alt çizginin altındaki nokta "5 saatten az"
    demektir: o zaman hours boş, below_chart True olur (sansürlü veri).
    """

    __tablename__ = "sleep_records"
    __table_args__ = (
        CheckConstraint(
            "(below_chart AND hours IS NULL) OR (NOT below_chart AND hours BETWEEN 5 AND 10)",
            name="hours_or_below_chart",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    day_id: Mapped[int] = mapped_column(ForeignKey("days.id", ondelete="CASCADE"), unique=True)
    hours: Mapped[float | None]
    below_chart: Mapped[bool] = mapped_column(server_default=text("false"))

    day: Mapped[Day] = relationship(back_populates="sleep")

    @property
    def night_start(self) -> dt.date:
        """Uykuya yatılan gün."""
        return self.day.date - dt.timedelta(days=1)


class Document(Base):
    """Anlamsal arama için bir metin ve onun vektörü (embedding).

    kind: "note" (ayın notu, ref "2026-03") ya da "habit" (tanım, ref slug).
    Vektörler veriden yeniden üretilebilir: `python -m habitlens.rag index`.
    """

    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("kind", "ref"),
        CheckConstraint("kind IN ('note', 'habit')", name="kind_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    ref: Mapped[str] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(64))  # vektörü üreten model
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))

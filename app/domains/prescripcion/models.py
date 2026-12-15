from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, proteger_inmutable


class Receta(Base):
    """Receta emitida. Inmutable: no se edita; se anula con un registro aparte."""

    __tablename__ = "recetas"

    id: Mapped[int] = mapped_column(primary_key=True)
    paciente_id: Mapped[int] = mapped_column(ForeignKey("pacientes.id"), index=True)
    medico_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    nota_id: Mapped[int | None] = mapped_column(ForeignKey("notas_clinicas.id"))
    emitida_en: Mapped[datetime] = mapped_column(DateTime)
    observaciones: Mapped[str | None] = mapped_column(Text)
    alerta_alergia_ignorada: Mapped[bool] = mapped_column(Boolean, default=False)
    justificacion_alergia: Mapped[str | None] = mapped_column(String(500))

    items: Mapped[list["RecetaItem"]] = relationship(order_by="RecetaItem.id", lazy="selectin")
    anulacion: Mapped["RecetaAnulacion | None"] = relationship(uselist=False, lazy="selectin")

    @property
    def codigo(self) -> str:
        return f"RX-{self.id:08d}"

    @property
    def estado(self) -> str:
        return "ANULADA" if self.anulacion else "EMITIDA"


class RecetaItem(Base):
    __tablename__ = "receta_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    receta_id: Mapped[int] = mapped_column(ForeignKey("recetas.id"), index=True)
    medicamento: Mapped[str] = mapped_column(String(150))
    concentracion: Mapped[str | None] = mapped_column(String(50))
    via: Mapped[str] = mapped_column(String(15))
    dosis: Mapped[str] = mapped_column(String(100))
    frecuencia: Mapped[str] = mapped_column(String(100))
    duracion_dias: Mapped[int]
    cantidad: Mapped[int]
    indicaciones: Mapped[str | None] = mapped_column(String(500))


class RecetaAnulacion(Base):
    __tablename__ = "receta_anulaciones"

    id: Mapped[int] = mapped_column(primary_key=True)
    receta_id: Mapped[int] = mapped_column(ForeignKey("recetas.id"), unique=True)
    anulada_por: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    anulada_en: Mapped[datetime] = mapped_column(DateTime)
    motivo: Mapped[str] = mapped_column(String(500))


for _tabla in (Receta, RecetaItem, RecetaAnulacion):
    proteger_inmutable(_tabla.__table__)

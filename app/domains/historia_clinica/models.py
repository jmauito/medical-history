from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, proteger_inmutable


class NotaClinica(Base):
    """Entrada de la historia clínica. Append-only y encadenada por hash.

    Nunca se modifica ni se borra (triggers + sin endpoints de edición).
    Las correcciones se registran como notas de tipo ADENDA que apuntan a la
    nota original mediante `nota_corregida_id`.
    """

    __tablename__ = "notas_clinicas"
    __table_args__ = (UniqueConstraint("paciente_id", "secuencia"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    paciente_id: Mapped[int] = mapped_column(ForeignKey("pacientes.id"), index=True)
    secuencia: Mapped[int]  # 1, 2, 3... por paciente
    tipo: Mapped[str] = mapped_column(String(15), index=True)
    autor_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    cita_id: Mapped[int | None] = mapped_column(ForeignKey("citas.id"))
    nota_corregida_id: Mapped[int | None] = mapped_column(
        ForeignKey("notas_clinicas.id"), index=True
    )
    motivo_consulta: Mapped[str | None] = mapped_column(String(500))
    subjetivo: Mapped[str | None] = mapped_column(Text)
    objetivo: Mapped[str | None] = mapped_column(Text)
    evaluacion: Mapped[str | None] = mapped_column(Text)
    plan: Mapped[str | None] = mapped_column(Text)
    signos_vitales: Mapped[str | None] = mapped_column(Text)  # JSON canónico
    creada_en: Mapped[datetime] = mapped_column(DateTime)
    hash_previo: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64), unique=True)

    diagnosticos: Mapped[list["Diagnostico"]] = relationship(
        order_by="Diagnostico.id", lazy="selectin"
    )


class Diagnostico(Base):
    __tablename__ = "diagnosticos"

    id: Mapped[int] = mapped_column(primary_key=True)
    nota_id: Mapped[int] = mapped_column(ForeignKey("notas_clinicas.id"), index=True)
    codigo_cie10: Mapped[str] = mapped_column(String(10), index=True)
    descripcion: Mapped[str] = mapped_column(String(300))
    tipo: Mapped[str] = mapped_column(String(12))


class Alergia(Base):
    """Registro inmutable. Una alergia se 'anula' agregando otro registro que
    la referencia en `anula_a_id`; el original permanece intacto."""

    __tablename__ = "alergias"

    id: Mapped[int] = mapped_column(primary_key=True)
    paciente_id: Mapped[int] = mapped_column(ForeignKey("pacientes.id"), index=True)
    sustancia: Mapped[str] = mapped_column(String(150))
    reaccion: Mapped[str | None] = mapped_column(String(300))
    severidad: Mapped[str] = mapped_column(String(10))
    registrada_por: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    creada_en: Mapped[datetime] = mapped_column(DateTime)
    anula_a_id: Mapped[int | None] = mapped_column(ForeignKey("alergias.id"), unique=True)
    motivo_anulacion: Mapped[str | None] = mapped_column(String(500))


for _tabla in (NotaClinica, Diagnostico, Alergia):
    proteger_inmutable(_tabla.__table__)

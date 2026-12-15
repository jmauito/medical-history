from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.fechas import ahora_utc


class Cita(Base):
    __tablename__ = "citas"
    __table_args__ = (
        Index("ix_citas_medico_inicio", "medico_id", "inicio"),
        Index("ix_citas_paciente_inicio", "paciente_id", "inicio"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    paciente_id: Mapped[int] = mapped_column(ForeignKey("pacientes.id"))
    medico_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    inicio: Mapped[datetime] = mapped_column(DateTime)
    fin: Mapped[datetime] = mapped_column(DateTime)
    motivo: Mapped[str | None] = mapped_column(String(500))
    estado: Mapped[str] = mapped_column(String(15), index=True)
    motivo_cancelacion: Mapped[str | None] = mapped_column(String(500))
    creada_por: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    creada_en: Mapped[datetime] = mapped_column(DateTime, default=ahora_utc)
    actualizada_en: Mapped[datetime] = mapped_column(DateTime, default=ahora_utc)

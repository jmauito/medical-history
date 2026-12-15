from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, proteger_inmutable
from app.core.fechas import ahora_utc


class EventoAuditoria(Base):
    """Bitácora append-only: quién hizo qué, sobre qué y cuándo."""

    __tablename__ = "eventos_auditoria"
    __table_args__ = (
        Index("ix_auditoria_paciente_fecha", "paciente_id", "ocurrido_en"),
        Index("ix_auditoria_usuario_fecha", "usuario_id", "ocurrido_en"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    ocurrido_en: Mapped[datetime] = mapped_column(DateTime, default=ahora_utc, index=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    username: Mapped[str | None] = mapped_column(String(50))
    rol: Mapped[str | None] = mapped_column(String(20))
    ip: Mapped[str | None] = mapped_column(String(45))
    accion: Mapped[str] = mapped_column(String(40), index=True)
    recurso_tipo: Mapped[str] = mapped_column(String(100))
    recurso_id: Mapped[str | None] = mapped_column(String(50))
    paciente_id: Mapped[int | None] = mapped_column(ForeignKey("pacientes.id"))
    resultado: Mapped[str] = mapped_column(String(10), default="OK")
    detalle: Mapped[str | None] = mapped_column(Text)  # JSON


proteger_inmutable(EventoAuditoria.__table__)

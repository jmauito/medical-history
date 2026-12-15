from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.fechas import ahora_utc


class Paciente(Base):
    """Datos demográficos: son mutables (cambian de domicilio, teléfono, etc.).
    Cada cambio queda en la bitácora de auditoría con valor anterior y nuevo.
    Lo inmutable es la información clínica, que vive en historia_clinica."""

    __tablename__ = "pacientes"
    __table_args__ = (UniqueConstraint("tipo_documento", "numero_documento"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo_documento: Mapped[str] = mapped_column(String(20))
    numero_documento: Mapped[str] = mapped_column(String(30), index=True)
    nombres: Mapped[str] = mapped_column(String(100))
    apellidos: Mapped[str] = mapped_column(String(100), index=True)
    fecha_nacimiento: Mapped[date] = mapped_column(Date)
    sexo: Mapped[str] = mapped_column(String(1))
    telefono: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(254))
    direccion: Mapped[str | None] = mapped_column(String(250))
    contacto_emergencia_nombre: Mapped[str | None] = mapped_column(String(150))
    contacto_emergencia_telefono: Mapped[str | None] = mapped_column(String(30))
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    creado_por: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    creado_en: Mapped[datetime] = mapped_column(DateTime, default=ahora_utc)
    actualizado_en: Mapped[datetime] = mapped_column(DateTime, default=ahora_utc)

    @property
    def numero_historia(self) -> str:
        return f"HC-{self.id:06d}"

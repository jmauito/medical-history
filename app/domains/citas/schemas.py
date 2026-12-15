from datetime import datetime, timedelta
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.fechas import FechaHoraUTC

DURACION_MAXIMA = timedelta(hours=8)


class EstadoCita(StrEnum):
    PROGRAMADA = "PROGRAMADA"
    CONFIRMADA = "CONFIRMADA"
    ATENDIDA = "ATENDIDA"
    CANCELADA = "CANCELADA"
    NO_ASISTIO = "NO_ASISTIO"


def _validar_rango(inicio: datetime, fin: datetime) -> None:
    if fin <= inicio:
        raise ValueError("fin debe ser posterior a inicio")
    if fin - inicio > DURACION_MAXIMA:
        raise ValueError("una cita no puede durar más de 8 horas")


class CitaCrear(BaseModel):
    paciente_id: int
    medico_id: int
    inicio: FechaHoraUTC
    fin: FechaHoraUTC
    motivo: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _rango(self):
        _validar_rango(self.inicio, self.fin)
        return self


class CitaReprogramar(BaseModel):
    inicio: FechaHoraUTC
    fin: FechaHoraUTC

    @model_validator(mode="after")
    def _rango(self):
        _validar_rango(self.inicio, self.fin)
        return self


class CitaCancelar(BaseModel):
    motivo: str = Field(min_length=5, max_length=500)


class CitaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    paciente_id: int
    medico_id: int
    inicio: datetime
    fin: datetime
    motivo: str | None
    estado: EstadoCita
    motivo_cancelacion: str | None
    creada_por: int
    creada_en: datetime
    actualizada_en: datetime

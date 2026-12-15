import json
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator


class EventoAuditoriaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ocurrido_en: datetime
    usuario_id: int | None
    username: str | None
    rol: str | None
    ip: str | None
    accion: str
    recurso_tipo: str
    recurso_id: str | None
    paciente_id: int | None
    resultado: str
    detalle: Any | None

    @field_validator("detalle", mode="before")
    @classmethod
    def _parsear_json(cls, valor):
        return json.loads(valor) if isinstance(valor, str) else valor

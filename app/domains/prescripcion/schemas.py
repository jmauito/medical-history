from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ViaAdministracion(StrEnum):
    ORAL = "ORAL"
    INTRAVENOSA = "INTRAVENOSA"
    INTRAMUSCULAR = "INTRAMUSCULAR"
    SUBCUTANEA = "SUBCUTANEA"
    TOPICA = "TOPICA"
    INHALATORIA = "INHALATORIA"
    OFTALMICA = "OFTALMICA"
    OTRA = "OTRA"


class ItemCrear(BaseModel):
    medicamento: str = Field(min_length=2, max_length=150)
    concentracion: str | None = Field(default=None, max_length=50)
    via: ViaAdministracion
    dosis: str = Field(min_length=1, max_length=100)
    frecuencia: str = Field(min_length=1, max_length=100)
    duracion_dias: int = Field(ge=1, le=365)
    cantidad: int = Field(ge=1, le=1000)
    indicaciones: str | None = Field(default=None, max_length=500)


class RecetaCrear(BaseModel):
    paciente_id: int
    nota_id: int | None = Field(
        default=None, description="Nota de CONSULTA a la que se asocia la receta"
    )
    items: list[ItemCrear] = Field(min_length=1, max_length=20)
    observaciones: str | None = Field(default=None, max_length=2000)
    confirmar_alergia: bool = Field(
        default=False,
        description="Debe ser true para emitir pese a una alerta de alergia; exige justificación",
    )
    justificacion_alergia: str | None = Field(default=None, min_length=10, max_length=500)

    @model_validator(mode="after")
    def _justificacion(self):
        if self.confirmar_alergia and not self.justificacion_alergia:
            raise ValueError("confirmar_alergia=true exige justificacion_alergia")
        return self


class RecetaAnular(BaseModel):
    motivo: str = Field(min_length=5, max_length=500)


class ItemOut(ItemCrear):
    model_config = ConfigDict(from_attributes=True)

    id: int


class AnulacionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    anulada_por: int
    anulada_en: datetime
    motivo: str


class RecetaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    codigo: str
    paciente_id: int
    medico_id: int
    nota_id: int | None
    emitida_en: datetime
    observaciones: str | None
    alerta_alergia_ignorada: bool
    justificacion_alergia: str | None
    estado: str
    anulacion: AnulacionOut | None
    items: list[ItemOut]

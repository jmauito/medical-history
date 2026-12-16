import json
import re
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CIE10 = r"^([A-TV-Z][0-9][0-9AB]|U(?:[0-7][0-9]|8[0-5]))(\.[0-9A-TV-Z]{1,4})?$"


class TipoNota(StrEnum):
    CONSULTA = "CONSULTA"
    ENFERMERIA = "ENFERMERIA"
    ADENDA = "ADENDA"


class TipoDiagnostico(StrEnum):
    PRESUNTIVO = "PRESUNTIVO"
    DEFINITIVO = "DEFINITIVO"


class Severidad(StrEnum):
    LEVE = "LEVE"
    MODERADA = "MODERADA"
    SEVERA = "SEVERA"


class SignosVitales(BaseModel):
    temperatura_c: float | None = Field(default=None, ge=25, le=45)
    frecuencia_cardiaca: int | None = Field(default=None, ge=0, le=300)
    frecuencia_respiratoria: int | None = Field(default=None, ge=0, le=100)
    presion_sistolica: int | None = Field(default=None, ge=20, le=350)
    presion_diastolica: int | None = Field(default=None, ge=10, le=250)
    saturacion_o2: int | None = Field(default=None, ge=0, le=100)
    peso_kg: float | None = Field(default=None, gt=0, le=700)
    talla_cm: float | None = Field(default=None, gt=0, le=280)
    glucosa_mg_dl: float | None = Field(default=None, ge=0, le=1500)


class DiagnosticoCrear(BaseModel):
    codigo_cie10: str
    descripcion: str = Field(min_length=3, max_length=300)
    tipo: TipoDiagnostico = TipoDiagnostico.PRESUNTIVO

    @field_validator("codigo_cie10", mode="before")
    @classmethod
    def _normalizar(cls, valor):
        if isinstance(valor, str):
            valor = valor.strip().upper()
        return valor

    @field_validator("codigo_cie10")
    @classmethod
    def _formato(cls, valor: str):
        if not re.match(CIE10, valor):
            raise ValueError("codigo_cie10 no tiene formato CIE-10 (ej. J00, E11.9)")
        return valor


class DiagnosticoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    codigo_cie10: str
    descripcion: str
    tipo: TipoDiagnostico


_TEXTO = Field(default=None, min_length=1, max_length=10000)


class NotaCrear(BaseModel):
    tipo: TipoNota
    cita_id: int | None = None
    nota_corregida_id: int | None = Field(
        default=None, description="Solo para ADENDA: id de la nota que se corrige o complementa"
    )
    motivo_consulta: str | None = Field(default=None, min_length=3, max_length=500)
    subjetivo: str | None = _TEXTO
    objetivo: str | None = _TEXTO
    evaluacion: str | None = _TEXTO
    plan: str | None = _TEXTO
    signos_vitales: SignosVitales | None = None
    diagnosticos: list[DiagnosticoCrear] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def _reglas_por_tipo(self):
        hay_texto = any([self.subjetivo, self.objetivo, self.evaluacion, self.plan])
        hay_signos = self.signos_vitales is not None and bool(
            self.signos_vitales.model_dump(exclude_none=True)
        )
        if self.tipo == TipoNota.CONSULTA:
            if not self.motivo_consulta:
                raise ValueError("CONSULTA requiere motivo_consulta")
            if not self.diagnosticos:
                raise ValueError("CONSULTA requiere al menos un diagnóstico")
            if self.nota_corregida_id is not None:
                raise ValueError("nota_corregida_id solo aplica a ADENDA")
        elif self.tipo == TipoNota.ENFERMERIA:
            if not (hay_texto or hay_signos):
                raise ValueError("ENFERMERIA requiere texto o signos vitales")
            if self.diagnosticos:
                raise ValueError("ENFERMERIA no registra diagnósticos")
            if self.nota_corregida_id is not None:
                raise ValueError("nota_corregida_id solo aplica a ADENDA")
        else:  # ADENDA
            if self.nota_corregida_id is None:
                raise ValueError("ADENDA requiere nota_corregida_id")
            if not hay_texto:
                raise ValueError("ADENDA requiere al menos un campo de texto")
            if self.diagnosticos or hay_signos or self.cita_id is not None:
                raise ValueError("ADENDA solo admite texto")
        return self


class NotaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    paciente_id: int
    secuencia: int
    tipo: TipoNota
    autor_id: int
    cita_id: int | None
    nota_corregida_id: int | None
    motivo_consulta: str | None
    subjetivo: str | None
    objetivo: str | None
    evaluacion: str | None
    plan: str | None
    signos_vitales: Any | None
    diagnosticos: list[DiagnosticoOut]
    creada_en: datetime
    hash_previo: str
    hash: str

    @field_validator("signos_vitales", mode="before")
    @classmethod
    def _parsear_json(cls, valor):
        return json.loads(valor) if isinstance(valor, str) else valor


class NotaDetalleOut(NotaOut):
    adendas: list[NotaOut] = []


class AlergiaCrear(BaseModel):
    sustancia: str = Field(min_length=2, max_length=150)
    reaccion: str | None = Field(default=None, max_length=300)
    severidad: Severidad


class AlergiaAnular(BaseModel):
    motivo: str = Field(min_length=5, max_length=500)


class AlergiaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    paciente_id: int
    sustancia: str
    reaccion: str | None
    severidad: Severidad
    registrada_por: int
    creada_en: datetime
    anula_a_id: int | None
    motivo_anulacion: str | None
    anulada: bool = False


class ResumenClinicoOut(BaseModel):
    paciente_id: int
    numero_historia: str
    total_notas: int
    ultima_nota_en: datetime | None
    alergias_activas: list[AlergiaOut]
    diagnosticos_recientes: list[DiagnosticoOut]


class InconsistenciaOut(BaseModel):
    nota_id: int
    secuencia: int
    motivo: str


class IntegridadOut(BaseModel):
    paciente_id: int
    integro: bool
    notas_verificadas: int
    primera_inconsistencia: InconsistenciaOut | None

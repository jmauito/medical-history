from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class TipoDocumento(StrEnum):
    CEDULA = "CEDULA"
    PASAPORTE = "PASAPORTE"
    OTRO = "OTRO"


class Sexo(StrEnum):
    M = "M"
    F = "F"
    O = "O"


class PacienteCrear(BaseModel):
    tipo_documento: TipoDocumento
    numero_documento: str = Field(min_length=3, max_length=30, pattern=r"^[A-Za-z0-9-]+$")
    nombres: str = Field(min_length=1, max_length=100)
    apellidos: str = Field(min_length=1, max_length=100)
    fecha_nacimiento: date
    sexo: Sexo
    telefono: str | None = Field(default=None, max_length=30)
    email: EmailStr | None = None
    direccion: str | None = Field(default=None, max_length=250)
    contacto_emergencia_nombre: str | None = Field(default=None, max_length=150)
    contacto_emergencia_telefono: str | None = Field(default=None, max_length=30)

    @field_validator("fecha_nacimiento")
    @classmethod
    def _no_futura(cls, valor: date):
        if valor > date.today():
            raise ValueError("fecha_nacimiento no puede ser futura")
        return valor


class PacienteActualizar(BaseModel):
    """El documento de identidad no se modifica por esta vía."""

    nombres: str | None = Field(default=None, min_length=1, max_length=100)
    apellidos: str | None = Field(default=None, min_length=1, max_length=100)
    fecha_nacimiento: date | None = None
    sexo: Sexo | None = None
    telefono: str | None = Field(default=None, max_length=30)
    email: EmailStr | None = None
    direccion: str | None = Field(default=None, max_length=250)
    contacto_emergencia_nombre: str | None = Field(default=None, max_length=150)
    contacto_emergencia_telefono: str | None = Field(default=None, max_length=30)

    @field_validator("fecha_nacimiento")
    @classmethod
    def _no_futura(cls, valor: date | None):
        if valor is not None and valor > date.today():
            raise ValueError("fecha_nacimiento no puede ser futura")
        return valor


class PacienteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    numero_historia: str
    tipo_documento: TipoDocumento
    numero_documento: str
    nombres: str
    apellidos: str
    fecha_nacimiento: date
    sexo: Sexo
    telefono: str | None
    email: str | None
    direccion: str | None
    contacto_emergencia_nombre: str | None
    contacto_emergencia_telefono: str | None
    activo: bool
    creado_en: datetime
    actualizado_en: datetime

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.domains.usuarios.roles import Permiso, Rol

_USERNAME = r"^[a-zA-Z0-9_.-]+$"


class UsuarioCrear(BaseModel):
    username: str = Field(min_length=3, max_length=50, pattern=_USERNAME)
    nombre_completo: str = Field(min_length=3, max_length=150)
    email: EmailStr | None = None
    password: str = Field(min_length=10, max_length=72)
    rol: Rol
    especialidad: str | None = Field(default=None, max_length=100)
    registro_profesional: str | None = Field(default=None, max_length=50)

    @model_validator(mode="after")
    def _medico_con_registro(self):
        if self.rol == Rol.MEDICO and not self.registro_profesional:
            raise ValueError("registro_profesional es obligatorio para el rol MEDICO")
        return self


class UsuarioActualizar(BaseModel):
    nombre_completo: str | None = Field(default=None, min_length=3, max_length=150)
    email: EmailStr | None = None
    rol: Rol | None = None
    especialidad: str | None = Field(default=None, max_length=100)
    registro_profesional: str | None = Field(default=None, max_length=50)


class UsuarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    nombre_completo: str
    email: str | None
    rol: Rol
    especialidad: str | None
    registro_profesional: str | None
    activo: bool
    creado_en: datetime


class MedicoOut(BaseModel):
    """Vista mínima para agendar citas."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre_completo: str
    especialidad: str | None


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class CambiarPassword(BaseModel):
    password_actual: str = Field(max_length=72)
    password_nueva: str = Field(min_length=10, max_length=72)


class ResetPassword(BaseModel):
    password_nueva: str = Field(min_length=10, max_length=72)


class RolOut(BaseModel):
    rol: Rol
    permisos: list[Permiso]

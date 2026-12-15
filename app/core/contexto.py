from dataclasses import dataclass

from app.domains.usuarios.roles import Rol


@dataclass(frozen=True)
class Contexto:
    """Quién realiza la operación y desde dónde. Lo consumen servicios y auditoría."""

    usuario_id: int
    username: str
    rol: Rol
    ip: str | None

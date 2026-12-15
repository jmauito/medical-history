from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.contexto import Contexto
from app.core.database import get_db
from app.core.errors import ErrorDominio
from app.core.security import decodificar_token
from app.domains.auditoria import service as auditoria
from app.domains.usuarios.models import Usuario
from app.domains.usuarios.roles import PERMISOS_POR_ROL, Permiso, Rol

oauth2 = OAuth2PasswordBearer(tokenUrl="/auth/login")

Db = Annotated[Session, Depends(get_db)]


def ip_cliente(request: Request) -> str | None:
    return request.client.host if request.client else None


def get_contexto(request: Request, token: Annotated[str, Depends(oauth2)], db: Db) -> Contexto:
    usuario = db.get(Usuario, decodificar_token(token))
    # Se consulta la BD en cada request: desactivar un usuario o cambiar su rol
    # surte efecto de inmediato, aunque su token siga vigente.
    if usuario is None or not usuario.activo:
        raise ErrorDominio(
            401, "NO_AUTENTICADO", "Usuario inexistente o inactivo",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return Contexto(usuario.id, usuario.username, Rol(usuario.rol), ip_cliente(request))


def requiere(permiso: Permiso):
    """Dependencia de FastAPI: exige el permiso y devuelve el contexto del usuario."""

    def dependencia(
        request: Request, ctx: Annotated[Contexto, Depends(get_contexto)], db: Db
    ) -> Contexto:
        if permiso not in PERMISOS_POR_ROL[ctx.rol]:
            auditoria.registrar(
                db, ctx, "ACCESO_DENEGADO", request.url.path, resultado="DENEGADO",
                detalle={"permiso_requerido": permiso.value, "metodo": request.method},
            )
            db.commit()
            raise ErrorDominio(
                403, "PROHIBIDO", f"El rol {ctx.rol.value} no tiene el permiso {permiso.value}"
            )
        return ctx

    return dependencia


UsuarioAutenticado = Annotated[Contexto, Depends(get_contexto)]

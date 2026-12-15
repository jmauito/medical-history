from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.security import OAuth2PasswordRequestForm

from app.core.contexto import Contexto
from app.core.deps import Db, UsuarioAutenticado, ip_cliente, requiere
from app.domains.usuarios import service
from app.domains.usuarios.roles import PERMISOS_POR_ROL, Permiso, Rol
from app.domains.usuarios.schemas import (
    CambiarPassword, MedicoOut, ResetPassword, RolOut, Token,
    UsuarioActualizar, UsuarioCrear, UsuarioOut,
)

auth_router = APIRouter(prefix="/auth", tags=["Autenticación"])
router = APIRouter(tags=["Usuarios y roles"])

Admin = Annotated[Contexto, Depends(requiere(Permiso.USUARIOS_GESTIONAR))]


@auth_router.post("/login", response_model=Token, summary="Iniciar sesión (OAuth2 password)")
def login(request: Request, form: Annotated[OAuth2PasswordRequestForm, Depends()], db: Db):
    token, vigencia = service.autenticar(db, form.username, form.password, ip_cliente(request))
    return Token(access_token=token, expires_in=vigencia)


@auth_router.get("/me", response_model=UsuarioOut, summary="Usuario autenticado")
def me(ctx: UsuarioAutenticado, db: Db):
    return service.obtener(db, ctx.usuario_id)


@auth_router.post(
    "/cambiar-password", status_code=status.HTTP_204_NO_CONTENT, summary="Cambiar mi contraseña"
)
def cambiar_password(datos: CambiarPassword, ctx: UsuarioAutenticado, db: Db):
    service.cambiar_password(db, ctx, datos.password_actual, datos.password_nueva)


@router.get("/roles", response_model=list[RolOut], summary="Roles y sus permisos")
def listar_roles(_: UsuarioAutenticado):
    return [RolOut(rol=r, permisos=sorted(PERMISOS_POR_ROL[r])) for r in Rol]


@router.get(
    "/usuarios/medicos", response_model=list[MedicoOut], summary="Médicos activos (para agendar)"
)
def listar_medicos(db: Db, _: Annotated[Contexto, Depends(requiere(Permiso.CITAS_LEER))]):
    return service.listar_medicos(db)


@router.post(
    "/usuarios", response_model=UsuarioOut, status_code=status.HTTP_201_CREATED,
    summary="Crear usuario",
)
def crear_usuario(datos: UsuarioCrear, ctx: Admin, db: Db):
    return service.crear(db, ctx, datos)


@router.get("/usuarios", response_model=list[UsuarioOut], summary="Listar usuarios")
def listar_usuarios(
    db: Db,
    _: Admin,
    rol: Rol | None = None,
    activo: bool | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    return service.listar(db, rol, activo, limit, offset)


@router.get("/usuarios/{usuario_id}", response_model=UsuarioOut, summary="Obtener usuario")
def obtener_usuario(usuario_id: int, db: Db, _: Admin):
    return service.obtener(db, usuario_id)


@router.patch("/usuarios/{usuario_id}", response_model=UsuarioOut, summary="Actualizar usuario")
def actualizar_usuario(usuario_id: int, datos: UsuarioActualizar, ctx: Admin, db: Db):
    return service.actualizar(db, ctx, usuario_id, datos)


@router.post(
    "/usuarios/{usuario_id}/activar", response_model=UsuarioOut, summary="Activar usuario"
)
def activar_usuario(usuario_id: int, ctx: Admin, db: Db):
    return service.cambiar_activo(db, ctx, usuario_id, True)


@router.post(
    "/usuarios/{usuario_id}/desactivar", response_model=UsuarioOut, summary="Desactivar usuario"
)
def desactivar_usuario(usuario_id: int, ctx: Admin, db: Db):
    return service.cambiar_activo(db, ctx, usuario_id, False)


@router.post(
    "/usuarios/{usuario_id}/resetear-password", status_code=status.HTTP_204_NO_CONTENT,
    summary="Establecer una nueva contraseña a un usuario",
)
def resetear_password(usuario_id: int, datos: ResetPassword, ctx: Admin, db: Db):
    service.resetear_password(db, ctx, usuario_id, datos.password_nueva)

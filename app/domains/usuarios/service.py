from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.contexto import Contexto
from app.core.errors import ErrorDominio, conflicto, no_encontrado
from app.core.fechas import ahora_utc
from app.core.security import crear_token, hash_password, verify_password
from app.domains.auditoria import service as auditoria
from app.domains.usuarios.models import Usuario
from app.domains.usuarios.roles import Rol
from app.domains.usuarios.schemas import UsuarioActualizar, UsuarioCrear

# Se verifica contra un hash falso cuando el usuario no existe para que el
# tiempo de respuesta no revele qué usernames son válidos.
_HASH_FALSO = hash_password("clave-falsa-para-igualar-tiempos")


def autenticar(db: Session, username: str, password: str, ip: str | None) -> tuple[str, int]:
    usuario = db.scalar(select(Usuario).where(Usuario.username == username))
    clave_ok = verify_password(password, usuario.password_hash if usuario else _HASH_FALSO)
    if usuario is None or not clave_ok or not usuario.activo:
        auditoria.registrar(
            db, None, "LOGIN", "sesion", resultado="FALLIDO", username=username, ip=ip
        )
        db.commit()
        raise ErrorDominio(
            401, "CREDENCIALES_INVALIDAS", "Usuario o contraseña incorrectos",
            headers={"WWW-Authenticate": "Bearer"},
        )
    ctx = Contexto(usuario.id, usuario.username, Rol(usuario.rol), ip)
    auditoria.registrar(db, ctx, "LOGIN", "sesion")
    db.commit()
    return crear_token(usuario.id)


def obtener(db: Session, usuario_id: int) -> Usuario:
    usuario = db.get(Usuario, usuario_id)
    if usuario is None:
        raise no_encontrado("Usuario", usuario_id)
    return usuario


def obtener_medico_activo(db: Session, medico_id: int) -> Usuario:
    usuario = obtener(db, medico_id)
    if usuario.rol != Rol.MEDICO or not usuario.activo:
        raise ErrorDominio(
            422, "MEDICO_INVALIDO", f"El usuario {medico_id} no es un médico activo"
        )
    return usuario


def listar_medicos(db: Session) -> list[Usuario]:
    consulta = (
        select(Usuario)
        .where(Usuario.rol == Rol.MEDICO, Usuario.activo.is_(True))
        .order_by(Usuario.nombre_completo)
    )
    return list(db.scalars(consulta))


def listar(
    db: Session, rol: Rol | None, activo: bool | None, limit: int, offset: int
) -> list[Usuario]:
    consulta = select(Usuario).order_by(Usuario.id).limit(limit).offset(offset)
    if rol is not None:
        consulta = consulta.where(Usuario.rol == rol)
    if activo is not None:
        consulta = consulta.where(Usuario.activo.is_(activo))
    return list(db.scalars(consulta))


def _validar_unicidad(db: Session, username: str | None, email: str | None, excluir_id: int | None):
    if username:
        existente = db.scalar(select(Usuario.id).where(Usuario.username == username))
        if existente and existente != excluir_id:
            raise conflicto("USERNAME_DUPLICADO", f"El username '{username}' ya existe")
    if email:
        existente = db.scalar(select(Usuario.id).where(Usuario.email == email))
        if existente and existente != excluir_id:
            raise conflicto("EMAIL_DUPLICADO", f"El email '{email}' ya está registrado")


def crear(db: Session, ctx: Contexto | None, datos: UsuarioCrear) -> Usuario:
    _validar_unicidad(db, datos.username, datos.email, None)
    usuario = Usuario(
        **datos.model_dump(exclude={"password"}),
        password_hash=hash_password(datos.password),
    )
    usuario.rol = datos.rol.value
    db.add(usuario)
    db.flush()
    auditoria.registrar(
        db, ctx, "CREAR", "usuario", usuario.id,
        detalle={"username": usuario.username, "rol": usuario.rol},
        username=None if ctx else "sistema",
    )
    db.commit()
    return usuario


def actualizar(db: Session, ctx: Contexto, usuario_id: int, datos: UsuarioActualizar) -> Usuario:
    usuario = obtener(db, usuario_id)
    cambios: dict[str, list] = {}
    for campo, valor in datos.model_dump(exclude_unset=True).items():
        if campo == "rol" and valor is not None:
            valor = valor.value
        if getattr(usuario, campo) != valor:
            cambios[campo] = [getattr(usuario, campo), valor]
    if not cambios:
        return usuario
    if "email" in cambios:
        _validar_unicidad(db, None, cambios["email"][1], usuario.id)
    if "rol" in cambios and usuario.id == ctx.usuario_id:
        raise ErrorDominio(422, "AUTO_CAMBIO_ROL", "No puedes cambiar tu propio rol")
    for campo, (_, nuevo) in cambios.items():
        setattr(usuario, campo, nuevo)
    if usuario.rol == Rol.MEDICO and not usuario.registro_profesional:
        raise ErrorDominio(
            422, "REGISTRO_REQUERIDO", "Un MEDICO requiere registro_profesional"
        )
    usuario.actualizado_en = ahora_utc()
    auditoria.registrar(db, ctx, "ACTUALIZAR", "usuario", usuario.id, detalle={"cambios": cambios})
    db.commit()
    return usuario


def cambiar_activo(db: Session, ctx: Contexto, usuario_id: int, activo: bool) -> Usuario:
    usuario = obtener(db, usuario_id)
    if not activo and usuario.id == ctx.usuario_id:
        raise ErrorDominio(422, "AUTO_DESACTIVACION", "No puedes desactivarte a ti mismo")
    if usuario.activo != activo:
        usuario.activo = activo
        usuario.actualizado_en = ahora_utc()
        auditoria.registrar(
            db, ctx, "ACTIVAR" if activo else "DESACTIVAR", "usuario", usuario.id
        )
        db.commit()
    return usuario


def cambiar_password(db: Session, ctx: Contexto, actual: str, nueva: str) -> None:
    usuario = obtener(db, ctx.usuario_id)
    if not verify_password(actual, usuario.password_hash):
        raise ErrorDominio(422, "PASSWORD_ACTUAL_INCORRECTA", "La contraseña actual no coincide")
    usuario.password_hash = hash_password(nueva)
    usuario.actualizado_en = ahora_utc()
    auditoria.registrar(db, ctx, "CAMBIAR_PASSWORD", "usuario", usuario.id)
    db.commit()


def resetear_password(db: Session, ctx: Contexto, usuario_id: int, nueva: str) -> None:
    usuario = obtener(db, usuario_id)
    usuario.password_hash = hash_password(nueva)
    usuario.actualizado_en = ahora_utc()
    auditoria.registrar(db, ctx, "RESETEAR_PASSWORD", "usuario", usuario.id)
    db.commit()


def asegurar_admin_inicial(db: Session) -> None:
    """Crea el administrador inicial si todavía no existe ninguno."""
    hay_admin = db.scalar(select(Usuario.id).where(Usuario.rol == Rol.ADMIN).limit(1))
    if hay_admin:
        return
    crear(
        db,
        None,
        UsuarioCrear(
            username=settings.admin_username,
            nombre_completo=settings.admin_nombre,
            password=settings.admin_password,
            rol=Rol.ADMIN,
        ),
    )

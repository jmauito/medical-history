from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.contexto import Contexto
from app.core.errors import ErrorDominio, conflicto, no_encontrado
from app.core.fechas import ahora_utc
from app.domains.auditoria import service as auditoria
from app.domains.pacientes.models import Paciente
from app.domains.pacientes.schemas import PacienteActualizar, PacienteCrear


def obtener(db: Session, paciente_id: int) -> Paciente:
    paciente = db.get(Paciente, paciente_id)
    if paciente is None:
        raise no_encontrado("Paciente", paciente_id)
    return paciente


def obtener_activo(db: Session, paciente_id: int) -> Paciente:
    paciente = obtener(db, paciente_id)
    if not paciente.activo:
        raise ErrorDominio(
            422, "PACIENTE_INACTIVO", f"El paciente {paciente_id} está inactivo"
        )
    return paciente


def crear(db: Session, ctx: Contexto, datos: PacienteCrear) -> Paciente:
    existente = db.scalar(
        select(Paciente.id).where(
            Paciente.tipo_documento == datos.tipo_documento.value,
            Paciente.numero_documento == datos.numero_documento,
        )
    )
    if existente:
        raise conflicto(
            "PACIENTE_DUPLICADO",
            "Ya existe un paciente con ese documento",
            {"paciente_id": existente},
        )
    paciente = Paciente(**datos.model_dump(), creado_por=ctx.usuario_id)
    db.add(paciente)
    db.flush()
    auditoria.registrar(db, ctx, "CREAR", "paciente", paciente.id, paciente.id)
    db.commit()
    return paciente


def buscar(
    db: Session, ctx: Contexto, q: str | None, activo: bool | None, limit: int, offset: int
) -> list[Paciente]:
    consulta = select(Paciente).order_by(Paciente.apellidos, Paciente.nombres)
    if q:
        patron = f"%{q.strip()}%"
        consulta = consulta.where(
            or_(
                Paciente.nombres.ilike(patron),
                Paciente.apellidos.ilike(patron),
                Paciente.numero_documento.ilike(patron),
            )
        )
    if activo is not None:
        consulta = consulta.where(Paciente.activo.is_(activo))
    resultado = list(db.scalars(consulta.limit(limit).offset(offset)))
    auditoria.registrar(
        db, ctx, "BUSCAR", "paciente", detalle={"q": q, "activo": activo, "resultados": len(resultado)}
    )
    db.commit()
    return resultado


def leer(db: Session, ctx: Contexto, paciente_id: int) -> Paciente:
    paciente = obtener(db, paciente_id)
    auditoria.registrar(db, ctx, "LEER", "paciente", paciente.id, paciente.id)
    db.commit()
    return paciente


def _texto(valor) -> str | None:
    return None if valor is None else str(valor)


def actualizar(db: Session, ctx: Contexto, paciente_id: int, datos: PacienteActualizar) -> Paciente:
    paciente = obtener(db, paciente_id)
    cambios: dict[str, list] = {}
    for campo, valor in datos.model_dump(exclude_unset=True).items():
        if campo in ("nombres", "apellidos", "fecha_nacimiento", "sexo") and valor is None:
            raise ErrorDominio(422, "CAMPO_OBLIGATORIO", f"{campo} no puede quedar vacío")
        actual = getattr(paciente, campo)
        if actual != valor:
            cambios[campo] = [_texto(actual), _texto(valor)]
            setattr(paciente, campo, valor)
    if not cambios:
        return paciente
    paciente.actualizado_en = ahora_utc()
    auditoria.registrar(
        db, ctx, "ACTUALIZAR", "paciente", paciente.id, paciente.id, {"cambios": cambios}
    )
    db.commit()
    return paciente


def cambiar_activo(db: Session, ctx: Contexto, paciente_id: int, activo: bool) -> Paciente:
    paciente = obtener(db, paciente_id)
    if paciente.activo != activo:
        paciente.activo = activo
        paciente.actualizado_en = ahora_utc()
        auditoria.registrar(
            db, ctx, "ACTIVAR" if activo else "DESACTIVAR", "paciente", paciente.id, paciente.id
        )
        db.commit()
    return paciente

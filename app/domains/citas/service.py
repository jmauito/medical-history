from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.contexto import Contexto
from app.core.errors import ErrorDominio, conflicto, no_encontrado
from app.core.fechas import ahora_utc
from app.domains.auditoria import service as auditoria
from app.domains.citas.models import Cita
from app.domains.citas.schemas import CitaCrear, CitaReprogramar, EstadoCita
from app.domains.pacientes import service as pacientes
from app.domains.usuarios import service as usuarios

E = EstadoCita
ESTADOS_VIGENTES = (E.PROGRAMADA, E.CONFIRMADA)

TRANSICIONES: dict[EstadoCita, set[EstadoCita]] = {
    E.PROGRAMADA: {E.CONFIRMADA, E.ATENDIDA, E.CANCELADA, E.NO_ASISTIO},
    E.CONFIRMADA: {E.ATENDIDA, E.CANCELADA, E.NO_ASISTIO},
    E.ATENDIDA: set(),
    E.CANCELADA: set(),
    E.NO_ASISTIO: set(),
}


def obtener(db: Session, cita_id: int) -> Cita:
    cita = db.get(Cita, cita_id)
    if cita is None:
        raise no_encontrado("Cita", cita_id)
    return cita


def leer(db: Session, ctx: Contexto, cita_id: int) -> Cita:
    cita = obtener(db, cita_id)
    auditoria.registrar(db, ctx, "LEER", "cita", cita.id, cita.paciente_id)
    db.commit()
    return cita


def _validar_sin_solape(
    db: Session, paciente_id: int, medico_id: int, inicio: datetime, fin: datetime,
    excluir_id: int | None = None,
) -> None:
    for campo, valor, codigo, quien in (
        (Cita.medico_id, medico_id, "MEDICO_OCUPADO", "El médico"),
        (Cita.paciente_id, paciente_id, "PACIENTE_OCUPADO", "El paciente"),
    ):
        consulta = select(Cita.id).where(
            campo == valor,
            Cita.estado.in_([e.value for e in ESTADOS_VIGENTES]),
            Cita.inicio < fin,
            Cita.fin > inicio,
        )
        if excluir_id is not None:
            consulta = consulta.where(Cita.id != excluir_id)
        choque = db.scalar(consulta.limit(1))
        if choque:
            raise conflicto(codigo, f"{quien} ya tiene una cita en ese horario", {"cita_id": choque})


def _exigir_futuro(inicio: datetime) -> None:
    if inicio <= ahora_utc():
        raise ErrorDominio(422, "FECHA_PASADA", "La cita debe iniciar en el futuro")


def crear(db: Session, ctx: Contexto, datos: CitaCrear) -> Cita:
    _exigir_futuro(datos.inicio)
    pacientes.obtener_activo(db, datos.paciente_id)
    usuarios.obtener_medico_activo(db, datos.medico_id)
    _validar_sin_solape(db, datos.paciente_id, datos.medico_id, datos.inicio, datos.fin)
    cita = Cita(**datos.model_dump(), estado=E.PROGRAMADA.value, creada_por=ctx.usuario_id)
    db.add(cita)
    db.flush()
    auditoria.registrar(
        db, ctx, "CREAR", "cita", cita.id, cita.paciente_id,
        {"medico_id": cita.medico_id, "inicio": cita.inicio},
    )
    db.commit()
    return cita


def listar(
    db: Session, ctx: Contexto, *, paciente_id: int | None, medico_id: int | None,
    estado: EstadoCita | None, desde: datetime | None, hasta: datetime | None,
    limit: int, offset: int,
) -> list[Cita]:
    consulta = select(Cita).order_by(Cita.inicio).limit(limit).offset(offset)
    if paciente_id is not None:
        consulta = consulta.where(Cita.paciente_id == paciente_id)
    if medico_id is not None:
        consulta = consulta.where(Cita.medico_id == medico_id)
    if estado is not None:
        consulta = consulta.where(Cita.estado == estado.value)
    if desde is not None:
        consulta = consulta.where(Cita.inicio >= desde)
    if hasta is not None:
        consulta = consulta.where(Cita.inicio <= hasta)
    resultado = list(db.scalars(consulta))
    auditoria.registrar(
        db, ctx, "BUSCAR", "cita", paciente_id=paciente_id,
        detalle={"medico_id": medico_id, "estado": estado, "resultados": len(resultado)},
    )
    db.commit()
    return resultado


def _transicionar(cita: Cita, destino: EstadoCita) -> None:
    if destino not in TRANSICIONES[EstadoCita(cita.estado)]:
        raise ErrorDominio(
            409, "TRANSICION_INVALIDA",
            f"No se puede pasar una cita de {cita.estado} a {destino.value}",
        )
    cita.estado = destino.value
    cita.actualizada_en = ahora_utc()


def cambiar_estado(
    db: Session, ctx: Contexto, cita_id: int, destino: EstadoCita, motivo: str | None = None
) -> Cita:
    cita = obtener(db, cita_id)
    anterior = cita.estado
    _transicionar(cita, destino)
    if destino == E.CANCELADA:
        cita.motivo_cancelacion = motivo
    auditoria.registrar(
        db, ctx, f"CITA_{destino.value}", "cita", cita.id, cita.paciente_id,
        {"estado": [anterior, destino.value], "motivo": motivo},
    )
    db.commit()
    return cita


def reprogramar(db: Session, ctx: Contexto, cita_id: int, datos: CitaReprogramar) -> Cita:
    cita = obtener(db, cita_id)
    if EstadoCita(cita.estado) not in ESTADOS_VIGENTES:
        raise ErrorDominio(
            409, "TRANSICION_INVALIDA", f"Una cita {cita.estado} no se puede reprogramar"
        )
    _exigir_futuro(datos.inicio)
    _validar_sin_solape(db, cita.paciente_id, cita.medico_id, datos.inicio, datos.fin, cita.id)
    anterior = {"inicio": cita.inicio, "fin": cita.fin}
    cita.inicio, cita.fin = datos.inicio, datos.fin
    cita.estado = E.PROGRAMADA.value
    cita.actualizada_en = ahora_utc()
    auditoria.registrar(
        db, ctx, "REPROGRAMAR", "cita", cita.id, cita.paciente_id,
        {"anterior": anterior, "nuevo": {"inicio": cita.inicio, "fin": cita.fin}},
    )
    db.commit()
    return cita


def marcar_atendida_en_transaccion(db: Session, cita_id: int, paciente_id: int) -> None:
    """La usa historia_clínica al registrar una consulta ligada a una cita.

    No hace commit: se confirma junto con la nota clínica.
    """
    cita = obtener(db, cita_id)
    if cita.paciente_id != paciente_id:
        raise ErrorDominio(422, "CITA_AJENA", "La cita pertenece a otro paciente")
    _transicionar(cita, E.ATENDIDA)

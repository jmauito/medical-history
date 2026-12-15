import json
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.contexto import Contexto
from app.core.errors import no_encontrado
from app.core.fechas import ahora_utc
from app.domains.auditoria.models import EventoAuditoria


def registrar(
    db: Session,
    ctx: Contexto | None,
    accion: str,
    recurso_tipo: str,
    recurso_id: Any = None,
    paciente_id: int | None = None,
    detalle: dict | None = None,
    resultado: str = "OK",
    *,
    username: str | None = None,
    ip: str | None = None,
) -> None:
    """Agrega el evento a la sesión actual SIN hacer commit.

    El llamador confirma la transacción, de modo que la operación y su
    registro de auditoría se guardan juntos o no se guarda ninguno.
    """
    db.add(
        EventoAuditoria(
            ocurrido_en=ahora_utc(),
            usuario_id=ctx.usuario_id if ctx else None,
            username=ctx.username if ctx else username,
            rol=ctx.rol.value if ctx else None,
            ip=ctx.ip if ctx else ip,
            accion=accion,
            recurso_tipo=recurso_tipo,
            recurso_id=None if recurso_id is None else str(recurso_id),
            paciente_id=paciente_id,
            resultado=resultado,
            detalle=json.dumps(detalle, ensure_ascii=False, default=str) if detalle else None,
        )
    )


def listar(
    db: Session,
    *,
    usuario_id: int | None,
    paciente_id: int | None,
    accion: str | None,
    recurso_tipo: str | None,
    resultado: str | None,
    desde: datetime | None,
    hasta: datetime | None,
    limit: int,
    offset: int,
) -> list[EventoAuditoria]:
    consulta = select(EventoAuditoria).order_by(EventoAuditoria.id.desc())
    filtros = {
        EventoAuditoria.usuario_id: usuario_id,
        EventoAuditoria.paciente_id: paciente_id,
        EventoAuditoria.accion: accion.upper() if accion else None,
        EventoAuditoria.recurso_tipo: recurso_tipo,
        EventoAuditoria.resultado: resultado.upper() if resultado else None,
    }
    for columna, valor in filtros.items():
        if valor is not None:
            consulta = consulta.where(columna == valor)
    if desde is not None:
        consulta = consulta.where(EventoAuditoria.ocurrido_en >= desde)
    if hasta is not None:
        consulta = consulta.where(EventoAuditoria.ocurrido_en <= hasta)
    return list(db.scalars(consulta.limit(limit).offset(offset)))


def obtener(db: Session, evento_id: int) -> EventoAuditoria:
    evento = db.get(EventoAuditoria, evento_id)
    if evento is None:
        raise no_encontrado("Evento de auditoría", evento_id)
    return evento

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.contexto import Contexto
from app.core.errors import ErrorDominio, conflicto, no_encontrado
from app.core.fechas import ahora_utc
from app.domains.auditoria import service as auditoria
from app.domains.historia_clinica import service as historia
from app.domains.historia_clinica.schemas import TipoNota
from app.domains.pacientes import service as pacientes
from app.domains.prescripcion.models import Receta, RecetaAnulacion, RecetaItem
from app.domains.prescripcion.schemas import RecetaCrear


def _detectar_alergias(db: Session, paciente_id: int, datos: RecetaCrear) -> list[dict]:
    """Cruza cada medicamento con las alergias activas del paciente.

    Coincidencia por texto (subcadena, sin distinguir mayúsculas). Es una
    primera barrera: no reemplaza un catálogo de principios activos.
    """
    conflictos = []
    for alergia in historia.alergias_activas(db, paciente_id):
        sustancia = alergia.sustancia.strip().lower()
        for item in datos.items:
            medicamento = item.medicamento.strip().lower()
            if sustancia in medicamento or medicamento in sustancia:
                conflictos.append(
                    {
                        "medicamento": item.medicamento,
                        "alergia_id": alergia.id,
                        "sustancia": alergia.sustancia,
                        "severidad": alergia.severidad,
                    }
                )
    return conflictos


def emitir(db: Session, ctx: Contexto, datos: RecetaCrear) -> Receta:
    pacientes.obtener_activo(db, datos.paciente_id)

    if datos.nota_id is not None:
        nota = historia.obtener_nota(db, datos.nota_id)
        if nota.paciente_id != datos.paciente_id or nota.tipo != TipoNota.CONSULTA.value:
            raise ErrorDominio(
                422, "NOTA_INVALIDA", "nota_id debe ser una CONSULTA de este paciente"
            )

    conflictos = _detectar_alergias(db, datos.paciente_id, datos)
    if conflictos and not datos.confirmar_alergia:
        raise conflicto(
            "ALERTA_ALERGIA",
            "El paciente tiene alergias activas que coinciden con lo prescrito. "
            "Para emitir igualmente envía confirmar_alergia=true y justificacion_alergia.",
            {"conflictos": conflictos},
        )

    receta = Receta(
        paciente_id=datos.paciente_id,
        medico_id=ctx.usuario_id,
        nota_id=datos.nota_id,
        emitida_en=ahora_utc(),
        observaciones=datos.observaciones,
        alerta_alergia_ignorada=bool(conflictos),
        justificacion_alergia=datos.justificacion_alergia if conflictos else None,
        items=[RecetaItem(**item.model_dump(mode="json")) for item in datos.items],
    )
    db.add(receta)
    db.flush()
    auditoria.registrar(
        db, ctx, "CREAR", "receta", receta.id, receta.paciente_id,
        {"items": len(receta.items), "alerta_alergia_ignorada": bool(conflictos),
         "conflictos": conflictos or None},
    )
    db.commit()
    return receta


def obtener(db: Session, receta_id: int) -> Receta:
    receta = db.get(Receta, receta_id)
    if receta is None:
        raise no_encontrado("Receta", receta_id)
    return receta


def leer(db: Session, ctx: Contexto, receta_id: int) -> Receta:
    receta = obtener(db, receta_id)
    auditoria.registrar(db, ctx, "LEER", "receta", receta.id, receta.paciente_id)
    db.commit()
    return receta


def listar(
    db: Session, ctx: Contexto, *, paciente_id: int | None, medico_id: int | None,
    estado: str | None, limit: int, offset: int,
) -> list[Receta]:
    consulta = select(Receta).order_by(Receta.id.desc()).limit(limit).offset(offset)
    if paciente_id is not None:
        consulta = consulta.where(Receta.paciente_id == paciente_id)
    if medico_id is not None:
        consulta = consulta.where(Receta.medico_id == medico_id)
    if estado == "ANULADA":
        consulta = consulta.where(Receta.anulacion.has())
    elif estado == "EMITIDA":
        consulta = consulta.where(~Receta.anulacion.has())
    resultado = list(db.scalars(consulta))
    auditoria.registrar(
        db, ctx, "BUSCAR", "receta", paciente_id=paciente_id,
        detalle={"medico_id": medico_id, "estado": estado, "resultados": len(resultado)},
    )
    db.commit()
    return resultado


def anular(db: Session, ctx: Contexto, receta_id: int, motivo: str) -> Receta:
    receta = obtener(db, receta_id)
    if receta.medico_id != ctx.usuario_id:
        raise ErrorDominio(403, "PROHIBIDO", "Solo el médico que emitió la receta puede anularla")
    if receta.anulacion is not None:
        raise conflicto("RECETA_YA_ANULADA", "La receta ya está anulada")
    db.add(
        RecetaAnulacion(
            receta_id=receta.id, anulada_por=ctx.usuario_id, anulada_en=ahora_utc(), motivo=motivo
        )
    )
    auditoria.registrar(
        db, ctx, "ANULAR", "receta", receta.id, receta.paciente_id, {"motivo": motivo}
    )
    db.commit()
    db.refresh(receta)
    return receta

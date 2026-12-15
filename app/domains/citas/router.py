from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.contexto import Contexto
from app.core.deps import Db, requiere
from app.core.fechas import FechaHoraUTC
from app.domains.citas import service
from app.domains.citas.schemas import (
    CitaCancelar, CitaCrear, CitaOut, CitaReprogramar, EstadoCita,
)
from app.domains.usuarios.roles import Permiso

router = APIRouter(prefix="/citas", tags=["Citas"])

Lector = Annotated[Contexto, Depends(requiere(Permiso.CITAS_LEER))]
Gestor = Annotated[Contexto, Depends(requiere(Permiso.CITAS_GESTIONAR))]


@router.post("", response_model=CitaOut, status_code=status.HTTP_201_CREATED, summary="Agendar cita")
def agendar(datos: CitaCrear, ctx: Gestor, db: Db):
    return service.crear(db, ctx, datos)


@router.get("", response_model=list[CitaOut], summary="Listar citas (por inicio)")
def listar_citas(
    ctx: Lector,
    db: Db,
    paciente_id: int | None = None,
    medico_id: int | None = None,
    estado: EstadoCita | None = None,
    desde: FechaHoraUTC | None = None,
    hasta: FechaHoraUTC | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    return service.listar(
        db, ctx, paciente_id=paciente_id, medico_id=medico_id, estado=estado,
        desde=desde, hasta=hasta, limit=limit, offset=offset,
    )


@router.get("/{cita_id}", response_model=CitaOut, summary="Obtener cita")
def obtener_cita(cita_id: int, ctx: Lector, db: Db):
    return service.leer(db, ctx, cita_id)


@router.post("/{cita_id}/confirmar", response_model=CitaOut, summary="Confirmar cita")
def confirmar(cita_id: int, ctx: Gestor, db: Db):
    return service.cambiar_estado(db, ctx, cita_id, EstadoCita.CONFIRMADA)


@router.post("/{cita_id}/cancelar", response_model=CitaOut, summary="Cancelar cita")
def cancelar(cita_id: int, datos: CitaCancelar, ctx: Gestor, db: Db):
    return service.cambiar_estado(db, ctx, cita_id, EstadoCita.CANCELADA, datos.motivo)


@router.post("/{cita_id}/no-asistio", response_model=CitaOut, summary="Marcar inasistencia")
def no_asistio(cita_id: int, ctx: Gestor, db: Db):
    return service.cambiar_estado(db, ctx, cita_id, EstadoCita.NO_ASISTIO)


@router.post("/{cita_id}/reprogramar", response_model=CitaOut, summary="Reprogramar cita")
def reprogramar(cita_id: int, datos: CitaReprogramar, ctx: Gestor, db: Db):
    return service.reprogramar(db, ctx, cita_id, datos)

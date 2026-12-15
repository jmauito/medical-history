from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.contexto import Contexto
from app.core.deps import Db, requiere
from app.core.fechas import FechaHoraUTC
from app.domains.auditoria import service
from app.domains.auditoria.schemas import EventoAuditoriaOut
from app.domains.usuarios.roles import Permiso

router = APIRouter(prefix="/auditoria", tags=["Auditoría"])

Auditor = Annotated[Contexto, Depends(requiere(Permiso.AUDITORIA_LEER))]


@router.get(
    "/eventos", response_model=list[EventoAuditoriaOut],
    summary="Consultar la bitácora (más recientes primero)",
)
def listar_eventos(
    db: Db,
    _: Auditor,
    usuario_id: int | None = None,
    paciente_id: int | None = None,
    accion: str | None = None,
    recurso_tipo: str | None = None,
    resultado: str | None = Query(None, description="OK | FALLIDO | DENEGADO"),
    desde: FechaHoraUTC | None = None,
    hasta: FechaHoraUTC | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    return service.listar(
        db, usuario_id=usuario_id, paciente_id=paciente_id, accion=accion,
        recurso_tipo=recurso_tipo, resultado=resultado, desde=desde, hasta=hasta,
        limit=limit, offset=offset,
    )


@router.get("/eventos/{evento_id}", response_model=EventoAuditoriaOut, summary="Detalle de un evento")
def obtener_evento(evento_id: int, db: Db, _: Auditor):
    return service.obtener(db, evento_id)

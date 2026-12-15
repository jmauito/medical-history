from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status

from app.core.contexto import Contexto
from app.core.deps import Db, requiere
from app.domains.prescripcion import service
from app.domains.prescripcion.schemas import RecetaAnular, RecetaCrear, RecetaOut
from app.domains.usuarios.roles import Permiso

router = APIRouter(prefix="/prescripciones", tags=["Prescripción (inmutable)"])

Lector = Annotated[Contexto, Depends(requiere(Permiso.PRESCRIPCION_LEER))]
Prescriptor = Annotated[Contexto, Depends(requiere(Permiso.PRESCRIPCION_EMITIR))]


@router.post(
    "", response_model=RecetaOut, status_code=status.HTTP_201_CREATED,
    summary="Emitir receta (valida alergias activas)",
)
def emitir_receta(datos: RecetaCrear, ctx: Prescriptor, db: Db):
    return service.emitir(db, ctx, datos)


@router.get("", response_model=list[RecetaOut], summary="Listar recetas")
def listar_recetas(
    ctx: Lector,
    db: Db,
    paciente_id: int | None = None,
    medico_id: int | None = None,
    estado: Literal["EMITIDA", "ANULADA"] | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    return service.listar(
        db, ctx, paciente_id=paciente_id, medico_id=medico_id, estado=estado,
        limit=limit, offset=offset,
    )


@router.get("/{receta_id}", response_model=RecetaOut, summary="Obtener receta")
def obtener_receta(receta_id: int, ctx: Lector, db: Db):
    return service.leer(db, ctx, receta_id)


@router.post(
    "/{receta_id}/anular", response_model=RecetaOut,
    summary="Anular receta (registro aparte; la receta original no se modifica)",
)
def anular_receta(receta_id: int, datos: RecetaAnular, ctx: Prescriptor, db: Db):
    return service.anular(db, ctx, receta_id, datos.motivo)

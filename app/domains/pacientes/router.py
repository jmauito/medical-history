from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.contexto import Contexto
from app.core.deps import Db, requiere
from app.domains.pacientes import service
from app.domains.pacientes.schemas import PacienteActualizar, PacienteCrear, PacienteOut
from app.domains.usuarios.roles import Permiso

router = APIRouter(prefix="/pacientes", tags=["Pacientes"])

Lector = Annotated[Contexto, Depends(requiere(Permiso.PACIENTES_LEER))]
Escritor = Annotated[Contexto, Depends(requiere(Permiso.PACIENTES_ESCRIBIR))]


@router.post("", response_model=PacienteOut, status_code=status.HTTP_201_CREATED, summary="Registrar paciente")
def crear_paciente(datos: PacienteCrear, ctx: Escritor, db: Db):
    return service.crear(db, ctx, datos)


@router.get("", response_model=list[PacienteOut], summary="Buscar pacientes")
def buscar_pacientes(
    ctx: Lector,
    db: Db,
    q: str | None = Query(None, min_length=2, description="Nombre, apellido o documento"),
    activo: bool | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    return service.buscar(db, ctx, q, activo, limit, offset)


@router.get("/{paciente_id}", response_model=PacienteOut, summary="Obtener paciente")
def obtener_paciente(paciente_id: int, ctx: Lector, db: Db):
    return service.leer(db, ctx, paciente_id)


@router.patch("/{paciente_id}", response_model=PacienteOut, summary="Actualizar datos demográficos")
def actualizar_paciente(paciente_id: int, datos: PacienteActualizar, ctx: Escritor, db: Db):
    return service.actualizar(db, ctx, paciente_id, datos)


@router.post("/{paciente_id}/activar", response_model=PacienteOut, summary="Reactivar paciente")
def activar_paciente(paciente_id: int, ctx: Escritor, db: Db):
    return service.cambiar_activo(db, ctx, paciente_id, True)


@router.post("/{paciente_id}/desactivar", response_model=PacienteOut, summary="Desactivar paciente (sin borrado)")
def desactivar_paciente(paciente_id: int, ctx: Escritor, db: Db):
    return service.cambiar_activo(db, ctx, paciente_id, False)

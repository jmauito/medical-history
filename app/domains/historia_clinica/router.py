"""Historia clínica: solo lectura y alta de registros. No existen PUT/PATCH/DELETE."""
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.contexto import Contexto
from app.core.deps import Db, requiere
from app.core.fechas import FechaHoraUTC
from app.domains.historia_clinica import service
from app.domains.historia_clinica.schemas import (
    AlergiaAnular, AlergiaCrear, AlergiaOut, IntegridadOut, NotaCrear, NotaDetalleOut,
    NotaOut, ResumenClinicoOut, TipoNota,
)
from app.domains.usuarios.roles import Permiso

router = APIRouter(prefix="/historia-clinica", tags=["Historia clínica (inmutable)"])

Lector = Annotated[Contexto, Depends(requiere(Permiso.HISTORIA_LEER))]
Escritor = Annotated[Contexto, Depends(requiere(Permiso.HISTORIA_ESCRIBIR))]


@router.get(
    "/pacientes/{paciente_id}", response_model=ResumenClinicoOut,
    summary="Resumen clínico (alergias activas, diagnósticos recientes)",
)
def resumen(paciente_id: int, ctx: Lector, db: Db):
    return service.resumen(db, ctx, paciente_id)


@router.post(
    "/pacientes/{paciente_id}/notas", response_model=NotaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar nota clínica (CONSULTA, ENFERMERIA o ADENDA)",
)
def crear_nota(paciente_id: int, datos: NotaCrear, ctx: Escritor, db: Db):
    return service.crear_nota(db, ctx, paciente_id, datos)


@router.get(
    "/pacientes/{paciente_id}/notas", response_model=list[NotaOut],
    summary="Listar notas del paciente (más recientes primero)",
)
def listar_notas(
    paciente_id: int,
    ctx: Lector,
    db: Db,
    tipo: TipoNota | None = None,
    desde: FechaHoraUTC | None = None,
    hasta: FechaHoraUTC | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    return service.listar_notas(db, ctx, paciente_id, tipo, desde, hasta, limit, offset)


@router.get("/notas/{nota_id}", response_model=NotaDetalleOut, summary="Nota con sus adendas")
def leer_nota(nota_id: int, ctx: Lector, db: Db):
    return service.leer_nota(db, ctx, nota_id)


@router.get(
    "/pacientes/{paciente_id}/integridad", response_model=IntegridadOut,
    summary="Verificar la cadena de hashes de la historia",
)
def verificar_integridad(paciente_id: int, ctx: Lector, db: Db):
    return service.verificar_integridad(db, ctx, paciente_id)


@router.post(
    "/pacientes/{paciente_id}/alergias", response_model=AlergiaOut,
    status_code=status.HTTP_201_CREATED, summary="Registrar alergia",
)
def registrar_alergia(paciente_id: int, datos: AlergiaCrear, ctx: Escritor, db: Db):
    return service.registrar_alergia(db, ctx, paciente_id, datos)


@router.get(
    "/pacientes/{paciente_id}/alergias", response_model=list[AlergiaOut],
    summary="Listar alergias del paciente",
)
def listar_alergias(paciente_id: int, ctx: Lector, db: Db, incluir_anuladas: bool = False):
    return service.listar_alergias(db, ctx, paciente_id, incluir_anuladas)


@router.post(
    "/alergias/{alergia_id}/anular", response_model=AlergiaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Anular alergia (agrega un registro de anulación; el original no se toca)",
)
def anular_alergia(alergia_id: int, datos: AlergiaAnular, ctx: Escritor, db: Db):
    return service.anular_alergia(db, ctx, alergia_id, datos.motivo)

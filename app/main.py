from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.database import SessionLocal, init_db
from app.core.errors import registrar_manejadores
from app.domains.auditoria.router import router as auditoria_router
from app.domains.citas.router import router as citas_router
from app.domains.historia_clinica.router import router as historia_router
from app.domains.pacientes.router import router as pacientes_router
from app.domains.prescripcion.router import router as prescripcion_router
from app.domains.usuarios import service as usuarios_service
from app.domains.usuarios.router import auth_router, router as usuarios_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    with SessionLocal() as db:
        usuarios_service.asegurar_admin_inicial(db)
    yield


app = FastAPI(
    title="API de Historias Clínicas",
    version="0.1.0",
    description="MVP: pacientes, citas, historia clínica inmutable, prescripción, "
    "usuarios/roles y auditoría.",
    lifespan=lifespan,
)
registrar_manejadores(app)

for r in (
    auth_router, usuarios_router, pacientes_router, citas_router,
    historia_router, prescripcion_router, auditoria_router,
):
    app.include_router(r)


@app.get("/health", tags=["Sistema"], summary="Estado del servicio")
def health():
    return {"estado": "ok"}

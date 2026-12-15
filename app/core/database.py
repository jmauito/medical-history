from pathlib import Path

from sqlalchemy import DDL, Table, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    pass


def _crear_engine():
    url = settings.database_url
    if url.startswith("sqlite:///") and ":memory:" not in url:
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(url, connect_args={"check_same_thread": False})


engine = _crear_engine()


@event.listens_for(engine, "connect")
def _pragmas_sqlite(conexion, _):
    cursor = conexion.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def proteger_inmutable(tabla: Table) -> None:
    """Impide UPDATE y DELETE sobre la tabla a nivel de base de datos.

    Se instalan triggers al crear la tabla. Así la inmutabilidad no depende
    solo del código de la aplicación: ni un bug ni SQL manual pueden alterar
    ni borrar registros clínicos o de auditoría.
    """
    for operacion in ("UPDATE", "DELETE"):
        ddl = DDL(
            f"CREATE TRIGGER IF NOT EXISTS trg_{tabla.name}_no_{operacion.lower()} "
            f"BEFORE {operacion} ON {tabla.name} "
            f"BEGIN SELECT RAISE(ABORT, 'Registro inmutable: {tabla.name} no admite {operacion}'); END;"
        )
        event.listen(tabla, "after_create", ddl.execute_if(dialect="sqlite"))


def init_db() -> None:
    # Importar los modelos registra las tablas (y sus triggers) en Base.metadata.
    from app.domains.auditoria import models as _a  # noqa: F401
    from app.domains.citas import models as _c  # noqa: F401
    from app.domains.historia_clinica import models as _h  # noqa: F401
    from app.domains.pacientes import models as _p  # noqa: F401
    from app.domains.prescripcion import models as _r  # noqa: F401
    from app.domains.usuarios import models as _u  # noqa: F401

    Base.metadata.create_all(engine)

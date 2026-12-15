"""Todas las fechas-hora se almacenan y se exponen en UTC (naive en la BD)."""
from datetime import datetime, timezone
from typing import Annotated

from pydantic import AfterValidator


def ahora_utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def a_utc_naive(valor: datetime) -> datetime:
    """Convierte a UTC; un valor sin zona horaria se interpreta como UTC."""
    if valor.tzinfo is not None:
        valor = valor.astimezone(timezone.utc).replace(tzinfo=None)
    return valor


FechaHoraUTC = Annotated[datetime, AfterValidator(a_utc_naive)]

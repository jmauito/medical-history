from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError


class ErrorDominio(Exception):
    """Error de negocio con formato de respuesta uniforme."""

    def __init__(
        self,
        status_code: int,
        codigo: str,
        mensaje: str,
        detalles: Any = None,
        headers: dict[str, str] | None = None,
    ):
        super().__init__(mensaje)
        self.status_code = status_code
        self.codigo = codigo
        self.mensaje = mensaje
        self.detalles = detalles
        self.headers = headers


def no_encontrado(recurso: str, identificador: Any) -> ErrorDominio:
    return ErrorDominio(404, "NO_ENCONTRADO", f"{recurso} {identificador} no existe")


def conflicto(codigo: str, mensaje: str, detalles: Any = None) -> ErrorDominio:
    return ErrorDominio(409, codigo, mensaje, detalles)


def registrar_manejadores(app: FastAPI) -> None:
    @app.exception_handler(ErrorDominio)
    async def _dominio(_: Request, exc: ErrorDominio):
        return JSONResponse(
            status_code=exc.status_code,
            content={"codigo": exc.codigo, "mensaje": exc.mensaje, "detalles": exc.detalles},
            headers=exc.headers,
        )

    @app.exception_handler(IntegrityError)
    async def _integridad(_: Request, __: IntegrityError):
        return JSONResponse(
            status_code=409,
            content={
                "codigo": "CONFLICTO",
                "mensaje": "La operación entra en conflicto con el estado actual de los datos",
                "detalles": None,
            },
        )

from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core.config import settings
from app.core.errors import ErrorDominio


def hash_password(password: str) -> str:
    # bcrypt solo considera los primeros 72 bytes.
    return bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode()[:72], hashed.encode())
    except ValueError:
        return False


def crear_token(usuario_id: int) -> tuple[str, int]:
    """Devuelve (token, segundos de vigencia)."""
    ahora = datetime.now(timezone.utc)
    vigencia = timedelta(minutes=settings.access_token_minutes)
    payload = {"sub": str(usuario_id), "iat": ahora, "exp": ahora + vigencia}
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, int(vigencia.total_seconds())


def decodificar_token(token: str) -> int:
    """Devuelve el id de usuario o lanza 401."""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        return int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise ErrorDominio(
            401,
            "TOKEN_INVALIDO",
            "Token inválido o expirado",
            headers={"WWW-Authenticate": "Bearer"},
        )

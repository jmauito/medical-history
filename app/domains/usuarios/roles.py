from enum import StrEnum


class Rol(StrEnum):
    ADMIN = "ADMIN"
    MEDICO = "MEDICO"
    ENFERMERIA = "ENFERMERIA"
    ADMISION = "ADMISION"


class Permiso(StrEnum):
    USUARIOS_GESTIONAR = "usuarios:gestionar"
    AUDITORIA_LEER = "auditoria:leer"
    PACIENTES_LEER = "pacientes:leer"
    PACIENTES_ESCRIBIR = "pacientes:escribir"
    CITAS_LEER = "citas:leer"
    CITAS_GESTIONAR = "citas:gestionar"
    HISTORIA_LEER = "historia:leer"
    HISTORIA_ESCRIBIR = "historia:escribir"
    PRESCRIPCION_LEER = "prescripcion:leer"
    PRESCRIPCION_EMITIR = "prescripcion:emitir"


P = Permiso

# Principio de mínimo privilegio: el administrador gestiona el sistema pero no
# accede a la información clínica; admisión gestiona datos administrativos.
PERMISOS_POR_ROL: dict[Rol, frozenset[Permiso]] = {
    Rol.ADMIN: frozenset({
        P.USUARIOS_GESTIONAR, P.AUDITORIA_LEER, P.PACIENTES_LEER, P.CITAS_LEER,
    }),
    Rol.MEDICO: frozenset({
        P.PACIENTES_LEER, P.CITAS_LEER, P.CITAS_GESTIONAR,
        P.HISTORIA_LEER, P.HISTORIA_ESCRIBIR,
        P.PRESCRIPCION_LEER, P.PRESCRIPCION_EMITIR,
    }),
    Rol.ENFERMERIA: frozenset({
        P.PACIENTES_LEER, P.CITAS_LEER,
        P.HISTORIA_LEER, P.HISTORIA_ESCRIBIR,
        P.PRESCRIPCION_LEER,
    }),
    Rol.ADMISION: frozenset({
        P.PACIENTES_LEER, P.PACIENTES_ESCRIBIR, P.CITAS_LEER, P.CITAS_GESTIONAR,
    }),
}

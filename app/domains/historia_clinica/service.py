import functools
import hashlib
import json
import re
import unicodedata
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.contexto import Contexto
from app.core.errors import ErrorDominio, conflicto, no_encontrado
from app.core.fechas import a_utc_naive, ahora_utc
from app.domains.auditoria import service as auditoria
from app.domains.citas import service as citas
from app.domains.historia_clinica.models import Alergia, Diagnostico, NotaClinica
from app.domains.historia_clinica.schemas import (
    AlergiaCrear, AlergiaOut, DiagnosticoOut, InconsistenciaOut, IntegridadOut,
    NotaCrear, NotaDetalleOut, NotaOut, ResumenClinicoOut, TipoNota,
)
from app.domains.pacientes import service as pacientes
from app.domains.usuarios.roles import Rol

HASH_GENESIS = "0" * 64
LIMITE_MAXIMO = 50


def _pide_reintento_si_base_bloqueada(funcion):
    """FR-10: `database is locked` -> rollback y 503 que pide reintentar (nada queda guardado)."""

    @functools.wraps(funcion)
    def envuelta(db, *args, **kwargs):
        try:
            return funcion(db, *args, **kwargs)
        except OperationalError as exc:
            if "database is locked" not in str(exc.orig).lower():
                raise
            db.rollback()
            raise ErrorDominio(
                503, "BASE_OCUPADA", "La base de datos está ocupada; reintenta la operación",
                headers={"Retry-After": "1"},
            ) from exc

    return envuelta


# --------------------------------------------------------------------------
# Hash encadenado
# --------------------------------------------------------------------------
def calcular_hash(
    *, hash_previo: str, paciente_id: int, secuencia: int, tipo: str, autor_id: int,
    cita_id: int | None, nota_corregida_id: int | None, motivo_consulta: str | None,
    subjetivo: str | None, objetivo: str | None, evaluacion: str | None, plan: str | None,
    signos_vitales: dict | None, diagnosticos: list[dict], creada_en: datetime,
) -> str:
    """SHA-256 de (hash de la nota anterior + contenido canónico de esta nota).

    Alterar cualquier campo de cualquier nota, o quitar/insertar una nota,
    rompe la cadena y lo detecta `verificar_integridad`.
    """
    contenido = {
        "paciente_id": paciente_id, "secuencia": secuencia, "tipo": tipo,
        "autor_id": autor_id, "cita_id": cita_id, "nota_corregida_id": nota_corregida_id,
        "motivo_consulta": motivo_consulta, "subjetivo": subjetivo, "objetivo": objetivo,
        "evaluacion": evaluacion, "plan": plan, "signos_vitales": signos_vitales,
        "diagnosticos": diagnosticos,
        "creada_en": creada_en.strftime("%Y-%m-%dT%H:%M:%S.%f"),
    }
    canonico = json.dumps(contenido, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(f"{hash_previo}|{canonico}".encode()).hexdigest()


def _hash_de_nota(nota: NotaClinica) -> str:
    return calcular_hash(
        hash_previo=nota.hash_previo, paciente_id=nota.paciente_id, secuencia=nota.secuencia,
        tipo=nota.tipo, autor_id=nota.autor_id, cita_id=nota.cita_id,
        nota_corregida_id=nota.nota_corregida_id, motivo_consulta=nota.motivo_consulta,
        subjetivo=nota.subjetivo, objetivo=nota.objetivo, evaluacion=nota.evaluacion,
        plan=nota.plan,
        signos_vitales=json.loads(nota.signos_vitales) if nota.signos_vitales else None,
        diagnosticos=[
            {"codigo_cie10": d.codigo_cie10, "descripcion": d.descripcion, "tipo": d.tipo}
            for d in nota.diagnosticos
        ],
        creada_en=nota.creada_en,
    )


# --------------------------------------------------------------------------
# Notas clínicas
# --------------------------------------------------------------------------
def _exigir_rol_para_tipo(ctx: Contexto, tipo: TipoNota) -> None:
    permitidos = {
        TipoNota.CONSULTA: {Rol.MEDICO},
        TipoNota.ENFERMERIA: {Rol.MEDICO, Rol.ENFERMERIA},
        TipoNota.ADENDA: {Rol.MEDICO},
    }[tipo]
    if ctx.rol not in permitidos:
        raise ErrorDominio(
            403, "PROHIBIDO", f"El rol {ctx.rol.value} no puede registrar notas de tipo {tipo.value}"
        )


def _validar_contenido(datos: NotaCrear) -> None:
    """Reglas por tipo (CN-07), también para quien llame al service sin pasar por el schema."""

    def invalida(mensaje: str, codigo: str = "NOTA_INVALIDA") -> ErrorDominio:
        return ErrorDominio(422, codigo, mensaje)

    hay_texto = any(
        t and t.strip() for t in (datos.subjetivo, datos.objetivo, datos.evaluacion, datos.plan)
    )
    signos = datos.signos_vitales.model_dump(exclude_none=True) if datos.signos_vitales else {}

    if datos.tipo == TipoNota.CONSULTA:
        if datos.nota_corregida_id is not None:
            raise invalida("nota_corregida_id solo aplica a ADENDA")
        if datos.cita_id is None:  # NV-05
            raise invalida("CONSULTA requiere cita_id")
        if not (datos.motivo_consulta and datos.motivo_consulta.strip()):  # NV-02
            raise invalida("CONSULTA requiere motivo_consulta")
        if not datos.diagnosticos:
            raise invalida("CONSULTA requiere al menos un diagnóstico")
        codigos = [d.codigo_cie10.strip().upper() for d in datos.diagnosticos]
        if len(set(codigos)) != len(codigos):  # EQ-05
            raise invalida("Un diagnóstico no puede repetirse en la misma nota", "DIAGNOSTICO_DUPLICADO")
    elif datos.tipo == TipoNota.ENFERMERIA:
        if datos.cita_id is not None:  # CN-02
            raise invalida("ENFERMERIA no se asocia a una cita")
        if datos.nota_corregida_id is not None:
            raise invalida("nota_corregida_id solo aplica a ADENDA")
        if datos.diagnosticos:
            raise invalida("ENFERMERIA no registra diagnósticos")
        if not (hay_texto or signos):
            raise invalida("ENFERMERIA requiere texto o signos vitales")
    else:  # ADENDA
        if datos.nota_corregida_id is None:
            raise invalida("ADENDA requiere nota_corregida_id")
        if not hay_texto:  # NV-02
            raise invalida("ADENDA requiere al menos un campo de texto")
        if datos.diagnosticos or signos or datos.cita_id is not None:
            raise invalida("ADENDA solo admite texto")

    sistolica, diastolica = signos.get("presion_sistolica"), signos.get("presion_diastolica")
    if sistolica is not None and diastolica is not None and diastolica > sistolica:  # FR-09
        raise invalida(
            "La presión diastólica no puede ser mayor que la sistólica", "SIGNOS_INCOHERENTES"
        )


@_pide_reintento_si_base_bloqueada
def crear_nota(db: Session, ctx: Contexto, paciente_id: int, datos: NotaCrear) -> NotaClinica:
    try:
        _exigir_rol_para_tipo(ctx, datos.tipo)
    except ErrorDominio:  # CN-08: el intento denegado deja rastro
        auditoria.registrar(
            db, ctx, "CREAR", "nota_clinica", paciente_id=paciente_id,
            detalle={"tipo": str(datos.tipo.value)}, resultado="DENEGADO",
        )
        db.commit()
        raise
    _validar_contenido(datos)

    if datos.tipo == TipoNota.ADENDA:
        pacientes.obtener(db, paciente_id)  # una adenda es válida aun si el paciente está inactivo
        original = db.get(NotaClinica, datos.nota_corregida_id)
        if original is None or original.paciente_id != paciente_id:
            raise ErrorDominio(
                422, "NOTA_INVALIDA", "nota_corregida_id no pertenece a este paciente"
            )
        if original.tipo == TipoNota.ADENDA.value:
            raise ErrorDominio(
                422, "NOTA_INVALIDA", "No se corrige una adenda: corrige la nota original"
            )
    else:
        pacientes.obtener_activo(db, paciente_id)

    ultima = db.scalar(
        select(NotaClinica)
        .where(NotaClinica.paciente_id == paciente_id)
        .order_by(NotaClinica.secuencia.desc())
        .limit(1)
    )
    secuencia = (ultima.secuencia + 1) if ultima else 1
    hash_previo = ultima.hash if ultima else HASH_GENESIS

    signos = (
        datos.signos_vitales.model_dump(exclude_none=True) if datos.signos_vitales else None
    ) or None
    diagnosticos = [
        {"codigo_cie10": d.codigo_cie10, "descripcion": d.descripcion, "tipo": d.tipo.value}
        for d in datos.diagnosticos
    ]
    creada_en = ahora_utc().replace(microsecond=0)  # FR-08: sin microsegundos
    campos = dict(
        paciente_id=paciente_id, secuencia=secuencia, tipo=datos.tipo.value,
        autor_id=ctx.usuario_id, cita_id=datos.cita_id,
        nota_corregida_id=datos.nota_corregida_id, motivo_consulta=datos.motivo_consulta,
        subjetivo=datos.subjetivo, objetivo=datos.objetivo, evaluacion=datos.evaluacion,
        plan=datos.plan,
    )
    hash_nota = calcular_hash(
        hash_previo=hash_previo, signos_vitales=signos, diagnosticos=diagnosticos,
        creada_en=creada_en, **campos,
    )
    nota = NotaClinica(
        **campos,
        signos_vitales=json.dumps(signos, sort_keys=True) if signos else None,
        creada_en=creada_en, hash_previo=hash_previo, hash=hash_nota,
        diagnosticos=[Diagnostico(**d) for d in diagnosticos],
    )

    if datos.cita_id is not None and datos.tipo == TipoNota.CONSULTA:
        cita = citas.obtener(db, datos.cita_id)
        if cita.medico_id != ctx.usuario_id:  # CN-03
            raise ErrorDominio(403, "CITA_DE_OTRO_MEDICO", "La cita pertenece a otro médico")
        if cita.inicio > ahora_utc():  # CN-04
            raise ErrorDominio(422, "CITA_FUTURA", "No se registra una consulta sobre una cita que aún no inicia")
        citas.marcar_atendida_en_transaccion(db, datos.cita_id, paciente_id)

    db.add(nota)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        causa = str(exc.orig).lower()
        if "unique" not in causa and "duplicate" not in causa:  # CN-01: FK u otra restricción
            raise ErrorDominio(
                422, "REFERENCIA_INVALIDA", "La nota referencia un registro que no existe"
            ) from exc
        raise conflicto(
            "ESCRITURA_CONCURRENTE",
            "Otra nota se registró al mismo tiempo en esta historia; reintenta",
        )
    auditoria.registrar(
        db, ctx, "CREAR", "nota_clinica", nota.id, paciente_id,
        {"tipo": nota.tipo, "secuencia": nota.secuencia},
    )
    db.commit()
    return nota


@_pide_reintento_si_base_bloqueada
def listar_notas(
    db: Session, ctx: Contexto, paciente_id: int, tipo: TipoNota | None,
    desde: datetime | None, hasta: datetime | None, limit: int, offset: int,
) -> list[NotaClinica]:
    if not 1 <= limit <= LIMITE_MAXIMO or offset < 0:  # FR-01, FR-05a
        raise ErrorDominio(
            422, "PARAMETROS_INVALIDOS", f"limit debe estar entre 1 y {LIMITE_MAXIMO} y offset ser >= 0"
        )
    desde = a_utc_naive(desde) if desde is not None else None  # FR-03
    hasta = a_utc_naive(hasta) if hasta is not None else None
    if desde is not None and hasta is not None and desde > hasta:  # FR-02
        raise ErrorDominio(422, "RANGO_INVALIDO", "desde no puede ser mayor que hasta")
    pacientes.obtener(db, paciente_id)
    consulta = (
        select(NotaClinica)
        .where(NotaClinica.paciente_id == paciente_id)
        .order_by(NotaClinica.secuencia.desc())
        .limit(limit).offset(offset)
    )
    if tipo is not None:
        consulta = consulta.where(NotaClinica.tipo == tipo.value)
    if desde is not None:
        consulta = consulta.where(NotaClinica.creada_en >= desde)
    if hasta is not None:
        consulta = consulta.where(NotaClinica.creada_en <= hasta)
    notas = list(db.scalars(consulta))
    auditoria.registrar(
        db, ctx, "LEER", "historia_clinica", paciente_id=paciente_id,
        detalle={"notas": len(notas), "tipo": tipo},
    )
    db.commit()
    return notas


def obtener_nota(db: Session, nota_id: int) -> NotaClinica:
    nota = db.get(NotaClinica, nota_id)
    if nota is None:
        raise no_encontrado("Nota clínica", nota_id)
    return nota


@_pide_reintento_si_base_bloqueada
def leer_nota(db: Session, ctx: Contexto, nota_id: int) -> NotaDetalleOut:
    nota = obtener_nota(db, nota_id)
    adendas = list(
        db.scalars(
            select(NotaClinica)
            .where(NotaClinica.nota_corregida_id == nota.id)
            .order_by(NotaClinica.secuencia)
        )
    )
    auditoria.registrar(db, ctx, "LEER", "nota_clinica", nota.id, nota.paciente_id)
    db.commit()
    detalle = NotaDetalleOut.model_validate(nota)
    detalle.adendas = [NotaOut.model_validate(a) for a in adendas]
    return detalle


@_pide_reintento_si_base_bloqueada
def verificar_integridad(db: Session, ctx: Contexto, paciente_id: int) -> IntegridadOut:
    pacientes.obtener(db, paciente_id)
    notas = list(
        db.scalars(
            select(NotaClinica)
            .where(NotaClinica.paciente_id == paciente_id)
            .order_by(NotaClinica.secuencia)
        )
    )
    problema: InconsistenciaOut | None = None
    previo, esperada = HASH_GENESIS, 1
    for nota in notas:
        motivo = None
        if nota.secuencia != esperada:
            motivo = f"Secuencia {nota.secuencia}, se esperaba {esperada}: falta una nota"
        elif nota.hash_previo != previo:
            motivo = "hash_previo no coincide con la nota anterior"
        elif _hash_de_nota(nota) != nota.hash:
            motivo = "El contenido no coincide con su hash: la nota fue alterada"
        if motivo:
            problema = InconsistenciaOut(nota_id=nota.id, secuencia=nota.secuencia, motivo=motivo)
            break
        previo, esperada = nota.hash, esperada + 1

    auditoria.registrar(
        db, ctx, "VERIFICAR_INTEGRIDAD", "historia_clinica", paciente_id=paciente_id,
        detalle={"integro": problema is None, "notas": len(notas)},
    )
    db.commit()
    return IntegridadOut(
        paciente_id=paciente_id, integro=problema is None,
        notas_verificadas=len(notas), primera_inconsistencia=problema,
    )


# --------------------------------------------------------------------------
# Alergias
# --------------------------------------------------------------------------
def _a_out(alergia: Alergia, anuladas: set[int]) -> AlergiaOut:
    salida = AlergiaOut.model_validate(alergia)
    salida.anulada = alergia.id in anuladas
    return salida


def _ids_anulados(db: Session, paciente_id: int) -> set[int]:
    return set(
        db.scalars(
            select(Alergia.anula_a_id).where(
                Alergia.paciente_id == paciente_id, Alergia.anula_a_id.is_not(None)
            )
        )
    )


def alergias_activas(db: Session, paciente_id: int) -> list[Alergia]:
    """Alergias vigentes (ni anuladas ni registros de anulación). Las usa prescripción."""
    anuladas = _ids_anulados(db, paciente_id)
    todas = db.scalars(
        select(Alergia)
        .where(Alergia.paciente_id == paciente_id, Alergia.anula_a_id.is_(None))
        .order_by(Alergia.id)
    )
    return [a for a in todas if a.id not in anuladas]


@_pide_reintento_si_base_bloqueada
def _clave_de_sustancia(texto: str) -> str:
    """EQ-01: casefold, sin acentos y con espacios recortados y colapsados."""
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    )
    return re.sub(r"\s+", " ", sin_acentos.casefold()).strip()


def registrar_alergia(db: Session, ctx: Contexto, paciente_id: int, datos: AlergiaCrear) -> AlergiaOut:
    sustancia = datos.sustancia.strip()
    if len(sustancia) < 2:  # NV-01: el largo mínimo se mide después del strip
        raise ErrorDominio(422, "ALERGIA_INVALIDA", "La sustancia debe tener al menos 2 caracteres")
    pacientes.obtener_activo(db, paciente_id)
    clave = _clave_de_sustancia(sustancia)
    if any(_clave_de_sustancia(a.sustancia) == clave for a in alergias_activas(db, paciente_id)):
        raise conflicto("ALERGIA_DUPLICADA", "El paciente ya tiene esa alergia activa")  # EQ-01
    reaccion = datos.reaccion if datos.reaccion and datos.reaccion.strip() else None  # NV-04
    alergia = Alergia(
        paciente_id=paciente_id, sustancia=sustancia, reaccion=reaccion,
        severidad=datos.severidad.value, registrada_por=ctx.usuario_id, creada_en=ahora_utc(),
    )
    db.add(alergia)
    db.flush()
    auditoria.registrar(
        db, ctx, "CREAR", "alergia", alergia.id, paciente_id,
        {"sustancia": alergia.sustancia, "severidad": alergia.severidad},
    )
    db.commit()
    return _a_out(alergia, set())


@_pide_reintento_si_base_bloqueada
def anular_alergia(db: Session, ctx: Contexto, alergia_id: int, motivo: str) -> AlergiaOut:
    original = db.get(Alergia, alergia_id)
    if original is None or original.anula_a_id is not None:
        raise no_encontrado("Alergia", alergia_id)
    if alergia_id in _ids_anulados(db, original.paciente_id):
        raise conflicto("ALERGIA_YA_ANULADA", "La alergia ya fue anulada")
    anulacion = Alergia(
        paciente_id=original.paciente_id, sustancia=original.sustancia,
        severidad=original.severidad, registrada_por=ctx.usuario_id, creada_en=ahora_utc(),
        anula_a_id=original.id, motivo_anulacion=motivo,
    )
    db.add(anulacion)
    db.flush()
    auditoria.registrar(
        db, ctx, "ANULAR", "alergia", original.id, original.paciente_id, {"motivo": motivo}
    )
    db.commit()
    return _a_out(anulacion, set())


@_pide_reintento_si_base_bloqueada
def listar_alergias(
    db: Session, ctx: Contexto, paciente_id: int, incluir_anuladas: bool
) -> list[AlergiaOut]:
    pacientes.obtener(db, paciente_id)
    anuladas = _ids_anulados(db, paciente_id)
    consulta = select(Alergia).where(Alergia.paciente_id == paciente_id).order_by(Alergia.id)
    if not incluir_anuladas:
        consulta = consulta.where(Alergia.anula_a_id.is_(None), Alergia.id.not_in(list(anuladas) or [-1]))
    resultado = [_a_out(a, anuladas) for a in db.scalars(consulta)]
    auditoria.registrar(
        db, ctx, "LEER", "alergia", paciente_id=paciente_id, detalle={"cantidad": len(resultado)}
    )
    db.commit()
    return resultado


# --------------------------------------------------------------------------
# Resumen
# --------------------------------------------------------------------------
@_pide_reintento_si_base_bloqueada
def resumen(db: Session, ctx: Contexto, paciente_id: int) -> ResumenClinicoOut:
    paciente = pacientes.obtener(db, paciente_id)
    total, ultima = db.execute(
        select(func.count(NotaClinica.id), func.max(NotaClinica.creada_en)).where(
            NotaClinica.paciente_id == paciente_id
        )
    ).one()
    recientes = db.scalars(
        select(NotaClinica)
        .where(NotaClinica.paciente_id == paciente_id, NotaClinica.tipo == TipoNota.CONSULTA.value)
        .order_by(NotaClinica.secuencia.desc())
        .limit(3)
    )
    diagnosticos = [DiagnosticoOut.model_validate(d) for n in recientes for d in n.diagnosticos]
    activas = [_a_out(a, set()) for a in alergias_activas(db, paciente_id)]
    auditoria.registrar(db, ctx, "LEER", "resumen_clinico", paciente_id=paciente_id)
    db.commit()
    return ResumenClinicoOut(
        paciente_id=paciente_id, numero_historia=paciente.numero_historia, total_notas=total,
        ultima_nota_en=ultima, alergias_activas=activas, diagnosticos_recientes=diagnosticos,
    )

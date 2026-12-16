import os

# Settings exige estos valores al importarse; deben existir antes de importar `app`.
os.environ.setdefault("JWT_SECRET", "x" * 40)
os.environ.setdefault("ADMIN_PASSWORD", "password-de-prueba-1")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import unittest  # noqa: E402
from datetime import date, timedelta, timezone  # noqa: E402
from unittest import mock  # noqa: E402

from pydantic import ValidationError  # noqa: E402
from sqlalchemy import create_engine, event, func, select  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core.contexto import Contexto  # noqa: E402
from app.core.database import Base  # noqa: E402
from app.core.errors import ErrorDominio  # noqa: E402
from app.core.fechas import ahora_utc  # noqa: E402
from app.domains.auditoria import models as _auditoria  # noqa: E402,F401
from app.domains.auditoria.models import EventoAuditoria  # noqa: E402
from app.domains.citas import models as _citas  # noqa: E402,F401
from app.domains.citas.models import Cita  # noqa: E402
from app.domains.historia_clinica import models as _historia  # noqa: E402,F401
from app.domains.historia_clinica import service  # noqa: E402
from app.domains.historia_clinica.models import NotaClinica  # noqa: E402
from app.domains.historia_clinica.schemas import (  # noqa: E402
    AlergiaCrear, DiagnosticoCrear, NotaCrear, Severidad, SignosVitales, TipoNota,
)
from app.domains.pacientes import models as _pacientes  # noqa: E402,F401
from app.domains.pacientes.models import Paciente  # noqa: E402
from app.domains.prescripcion import models as _prescripcion  # noqa: E402,F401
from app.domains.usuarios import models as _usuarios  # noqa: E402,F401
from app.domains.usuarios.models import Usuario  # noqa: E402
from app.domains.usuarios.roles import Rol  # noqa: E402

# El contrato dice "error de validación" sin fijar la capa: puede rechazarlo el
# schema (ValidationError) o el service (ErrorDominio). Ambas cumplen.
RECHAZO_DE_VALIDACION = (ValidationError, ErrorDominio)
RECHAZO_DE_RANGO = (ErrorDominio, ValueError)

DX = DiagnosticoCrear(codigo_cie10="J00", descripcion="Rinofaringitis aguda")


def consulta(cita_id, **extra) -> NotaCrear:
    base = dict(
        tipo=TipoNota.CONSULTA, motivo_consulta="Tos persistente",
        diagnosticos=[DX], cita_id=cita_id,
    )
    return NotaCrear(**{**base, **extra})


def enfermeria(**extra) -> NotaCrear:
    base = dict(tipo=TipoNota.ENFERMERIA, subjetivo="Paciente estable")
    return NotaCrear(**{**base, **extra})


def adenda(original_id, **extra) -> NotaCrear:
    base = dict(tipo=TipoNota.ADENDA, nota_corregida_id=original_id, plan="Aclaración")
    return NotaCrear(**{**base, **extra})


def _activar_claves_foraneas(conexion, _):
    conexion.execute("PRAGMA foreign_keys=ON")


class BaseServiceTest(unittest.TestCase):
    """Base de datos SQLite en memoria con los modelos y triggers reales."""

    def setUp(self):
        self.engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        event.listen(self.engine, "connect", _activar_claves_foraneas)
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine, autoflush=False, expire_on_commit=False)()
        self.addCleanup(self._cerrar)
        self._contador_pacientes = 0
        self.ctx_medico = self._contexto("medico", Rol.MEDICO)
        self.ctx_otro_medico = self._contexto("otro_medico", Rol.MEDICO)
        self.ctx_enfermeria = self._contexto("enfermera", Rol.ENFERMERIA)
        self.ctx_admision = self._contexto("admision", Rol.ADMISION)

    def _cerrar(self):
        self.db.close()
        self.engine.dispose()

    def _contexto(self, username, rol) -> Contexto:
        usuario = Usuario(
            username=username, nombre_completo=username, password_hash="x", rol=rol.value
        )
        self.db.add(usuario)
        self.db.commit()
        return Contexto(usuario_id=usuario.id, username=username, rol=rol, ip="127.0.0.1")

    def _paciente(self) -> Paciente:
        self._contador_pacientes += 1
        paciente = Paciente(
            tipo_documento="CC", numero_documento=f"{self._contador_pacientes:010d}",
            nombres="Ana", apellidos="Pérez", fecha_nacimiento=date(1990, 1, 1), sexo="F",
            activo=True, creado_por=self.ctx_medico.usuario_id,
        )
        self.db.add(paciente)
        self.db.commit()
        return paciente

    def _cita(self, paciente, ctx_medico=None, horas=-1, estado="PROGRAMADA") -> Cita:
        """Cita del médico indicado; por defecto ya iniciada (una hora atrás)."""
        ctx_medico = ctx_medico or self.ctx_medico
        inicio = ahora_utc() + timedelta(hours=horas)
        cita = Cita(
            paciente_id=paciente.id, medico_id=ctx_medico.usuario_id, inicio=inicio,
            fin=inicio + timedelta(minutes=30), estado=estado, creada_por=ctx_medico.usuario_id,
        )
        self.db.add(cita)
        self.db.commit()
        return cita

    def _consulta_registrada(self, paciente) -> NotaClinica:
        cita = self._cita(paciente)
        return service.crear_nota(self.db, self.ctx_medico, paciente.id, consulta(cita.id))

    def _crear_enfermerias(self, paciente, cantidad):
        return [
            service.crear_nota(self.db, self.ctx_enfermeria, paciente.id, enfermeria())
            for _ in range(cantidad)
        ]

    # Lecturas de lo que quedó confirmado en la base (descartan lo pendiente en la sesión).
    def _notas_guardadas(self, paciente) -> list[NotaClinica]:
        self.db.rollback()
        return list(
            self.db.scalars(select(NotaClinica).where(NotaClinica.paciente_id == paciente.id))
        )

    def _eventos_guardados(self) -> int:
        self.db.rollback()
        return self.db.scalar(select(func.count(EventoAuditoria.id)))

    def _estado_cita(self, cita) -> str:
        self.db.rollback()
        return self.db.get(Cita, cita.id).estado


# --------------------------------------------------------------------------
# crear_nota: reglas sobre la cita
# --------------------------------------------------------------------------
class CrearNotaCitaTest(BaseServiceTest):
    def test_enfermeria_con_cita_se_rechaza_y_no_toca_la_cita(self):
        # CN-02
        # Arrange
        paciente = self._paciente()
        cita = self._cita(paciente)
        # Act / Assert
        with self.assertRaises(RECHAZO_DE_VALIDACION):
            service.crear_nota(
                self.db, self.ctx_enfermeria, paciente.id, enfermeria(cita_id=cita.id)
            )
        self.assertEqual([], self._notas_guardadas(paciente))
        self.assertEqual("PROGRAMADA", self._estado_cita(cita))

    def test_enfermeria_sin_cita_sigue_siendo_valida(self):
        # CN-02
        # Arrange
        paciente = self._paciente()
        # Act
        nota = service.crear_nota(self.db, self.ctx_enfermeria, paciente.id, enfermeria())
        # Assert
        self.assertEqual("ENFERMERIA", nota.tipo)
        self.assertIsNone(nota.cita_id)

    def test_medico_no_registra_consulta_sobre_cita_de_otro_medico(self):
        # CN-03
        # Arrange
        paciente = self._paciente()
        cita_ajena = self._cita(paciente, ctx_medico=self.ctx_otro_medico)
        # Act / Assert
        with self.assertRaises(ErrorDominio):
            service.crear_nota(
                self.db, self.ctx_medico, paciente.id, consulta(cita_ajena.id)
            )
        self.assertEqual([], self._notas_guardadas(paciente))
        self.assertEqual("PROGRAMADA", self._estado_cita(cita_ajena))

    def test_medico_registra_consulta_sobre_su_propia_cita_y_la_marca_atendida(self):
        # CN-03
        # Arrange
        paciente = self._paciente()
        cita = self._cita(paciente, ctx_medico=self.ctx_medico)
        # Act
        nota = service.crear_nota(self.db, self.ctx_medico, paciente.id, consulta(cita.id))
        # Assert
        self.assertEqual(cita.id, nota.cita_id)
        self.assertEqual("ATENDIDA", self._estado_cita(cita))

    def test_consulta_sobre_cita_futura_se_rechaza_y_no_toca_la_cita(self):
        # CN-04
        # Arrange
        paciente = self._paciente()
        cita_futura = self._cita(paciente, horas=24)
        # Act / Assert
        with self.assertRaises(ErrorDominio):
            service.crear_nota(
                self.db, self.ctx_medico, paciente.id, consulta(cita_futura.id)
            )
        self.assertEqual([], self._notas_guardadas(paciente))
        self.assertEqual("PROGRAMADA", self._estado_cita(cita_futura))

    def test_consulta_sobre_cita_ya_iniciada_se_permite(self):
        # CN-04
        # Arrange
        paciente = self._paciente()
        cita_pasada = self._cita(paciente, horas=-1)
        # Act
        nota = service.crear_nota(
            self.db, self.ctx_medico, paciente.id, consulta(cita_pasada.id)
        )
        # Assert
        self.assertEqual("CONSULTA", nota.tipo)

    def test_consulta_exige_cita(self):
        # NV-05
        # Arrange
        paciente = self._paciente()
        # Act / Assert
        with self.assertRaises(RECHAZO_DE_VALIDACION):
            service.crear_nota(self.db, self.ctx_medico, paciente.id, consulta(None))
        self.assertEqual([], self._notas_guardadas(paciente))


# --------------------------------------------------------------------------
# crear_nota: contenido de la nota
# --------------------------------------------------------------------------
class CrearNotaContenidoTest(BaseServiceTest):
    def test_creada_en_de_enfermeria_se_guarda_sin_microsegundos(self):
        # FR-08
        # Arrange
        paciente = self._paciente()
        # Act
        nota = service.crear_nota(self.db, self.ctx_enfermeria, paciente.id, enfermeria())
        # Assert
        self.assertEqual(0, nota.creada_en.microsecond)
        self.assertEqual(0, self._notas_guardadas(paciente)[0].creada_en.microsecond)

    def test_creada_en_de_consulta_se_guarda_sin_microsegundos(self):
        # FR-08
        # Arrange
        paciente = self._paciente()
        # Act
        nota = self._consulta_registrada(paciente)
        # Assert
        self.assertEqual(0, nota.creada_en.microsecond)

    def test_diastolica_mayor_que_sistolica_se_rechaza_en_enfermeria(self):
        # FR-09
        # Arrange
        paciente = self._paciente()
        # Act / Assert
        with self.assertRaises(RECHAZO_DE_VALIDACION):
            service.crear_nota(
                self.db, self.ctx_enfermeria, paciente.id,
                enfermeria(
                    subjetivo=None,
                    signos_vitales=SignosVitales(presion_sistolica=120, presion_diastolica=130),
                ),
            )
        self.assertEqual([], self._notas_guardadas(paciente))

    def test_diastolica_mayor_que_sistolica_se_rechaza_en_consulta(self):
        # FR-09
        # Arrange
        paciente = self._paciente()
        cita = self._cita(paciente)
        # Act / Assert
        with self.assertRaises(RECHAZO_DE_VALIDACION):
            service.crear_nota(
                self.db, self.ctx_medico, paciente.id,
                consulta(
                    cita.id,
                    signos_vitales=SignosVitales(presion_sistolica=120, presion_diastolica=130),
                ),
            )
        self.assertEqual([], self._notas_guardadas(paciente))
        self.assertEqual("PROGRAMADA", self._estado_cita(cita))

    def test_presion_coherente_o_incompleta_se_acepta(self):
        # FR-09
        casos = {
            "120/80": SignosVitales(presion_sistolica=120, presion_diastolica=80),
            "solo sistolica": SignosVitales(presion_sistolica=120),
            "solo diastolica": SignosVitales(presion_diastolica=80),
        }
        for nombre, signos in casos.items():
            with self.subTest(caso=nombre):
                # Arrange
                paciente = self._paciente()
                # Act
                nota = service.crear_nota(
                    self.db, self.ctx_enfermeria, paciente.id,
                    enfermeria(subjetivo=None, signos_vitales=signos),
                )
                # Assert
                self.assertEqual("ENFERMERIA", nota.tipo)

    def test_codigos_cie10_de_la_letra_u_entre_u00_y_u85_se_aceptan(self):
        # EQ-03
        for codigo in ("U00", "U07.1", "U07.2", "U85"):
            with self.subTest(codigo=codigo):
                # Arrange
                paciente = self._paciente()
                cita = self._cita(paciente)
                diagnostico = DiagnosticoCrear(
                    codigo_cie10=codigo, descripcion="Diagnóstico de prueba"
                )
                # Act
                nota = service.crear_nota(
                    self.db, self.ctx_medico, paciente.id,
                    consulta(cita.id, diagnosticos=[diagnostico]),
                )
                # Assert
                self.assertEqual([codigo], [d.codigo_cie10 for d in nota.diagnosticos])

    def test_mismo_diagnostico_dos_veces_en_una_nota_se_rechaza(self):
        # EQ-05
        # Arrange
        paciente = self._paciente()
        cita = self._cita(paciente)
        # Act / Assert
        with self.assertRaises(RECHAZO_DE_VALIDACION):
            service.crear_nota(
                self.db, self.ctx_medico, paciente.id, consulta(cita.id, diagnosticos=[DX, DX])
            )
        self.assertEqual([], self._notas_guardadas(paciente))
        self.assertEqual("PROGRAMADA", self._estado_cita(cita))

    def test_duplicado_se_compara_con_el_codigo_ya_normalizado(self):
        # EQ-05
        # Arrange
        paciente = self._paciente()
        cita = self._cita(paciente)
        en_minuscula = DiagnosticoCrear(codigo_cie10="j00", descripcion="Rinofaringitis aguda")
        # Act / Assert
        with self.assertRaises(RECHAZO_DE_VALIDACION):
            service.crear_nota(
                self.db, self.ctx_medico, paciente.id,
                consulta(cita.id, diagnosticos=[DX, en_minuscula]),
            )
        self.assertEqual([], self._notas_guardadas(paciente))

    def test_diagnosticos_con_codigos_distintos_se_aceptan(self):
        # EQ-05
        # Arrange
        paciente = self._paciente()
        cita = self._cita(paciente)
        otro = DiagnosticoCrear(codigo_cie10="J01", descripcion="Sinusitis aguda")
        # Act
        nota = service.crear_nota(
            self.db, self.ctx_medico, paciente.id, consulta(cita.id, diagnosticos=[DX, otro])
        )
        # Assert
        self.assertEqual(["J00", "J01"], [d.codigo_cie10 for d in nota.diagnosticos])

    def test_adenda_con_texto_solo_de_espacios_se_rechaza(self):
        # NV-02
        # Arrange
        paciente = self._paciente()
        original = self._consulta_registrada(paciente)
        # Act / Assert
        with self.assertRaises(RECHAZO_DE_VALIDACION):
            service.crear_nota(
                self.db, self.ctx_medico, paciente.id, adenda(original.id, plan="   ")
            )
        self.assertEqual(1, len(self._notas_guardadas(paciente)))

    def test_consulta_con_motivo_solo_de_espacios_se_rechaza(self):
        # NV-02
        # Arrange
        paciente = self._paciente()
        cita = self._cita(paciente)
        # Act / Assert
        with self.assertRaises(RECHAZO_DE_VALIDACION):
            service.crear_nota(
                self.db, self.ctx_medico, paciente.id,
                consulta(cita.id, motivo_consulta="   "),
            )
        self.assertEqual([], self._notas_guardadas(paciente))
        self.assertEqual("PROGRAMADA", self._estado_cita(cita))

    def test_adenda_sin_nota_corregida_responde_nota_invalida(self):
        # NV-06
        # Arrange
        paciente = self._paciente()
        sin_referencia = NotaCrear.model_construct(
            tipo=TipoNota.ADENDA, nota_corregida_id=None, plan="Aclaración"
        )
        # Act
        with self.assertRaises(ErrorDominio) as contexto:
            service.crear_nota(self.db, self.ctx_medico, paciente.id, sin_referencia)
        # Assert
        self.assertEqual(422, contexto.exception.status_code)
        self.assertEqual("NOTA_INVALIDA", contexto.exception.codigo)

    def test_service_rechaza_consulta_con_nota_corregida_aunque_el_schema_se_omita(self):
        # CN-07
        # Arrange
        paciente = self._paciente()
        original = self._consulta_registrada(paciente)
        cita = self._cita(paciente)
        consulta_que_corrige = NotaCrear.model_construct(
            tipo=TipoNota.CONSULTA, cita_id=cita.id, nota_corregida_id=original.id,
            motivo_consulta="Tos persistente", diagnosticos=[DX],
        )
        # Act / Assert
        with self.assertRaises(ErrorDominio):
            service.crear_nota(self.db, self.ctx_medico, paciente.id, consulta_que_corrige)
        self.assertEqual(1, len(self._notas_guardadas(paciente)))
        self.assertEqual("PROGRAMADA", self._estado_cita(cita))


# --------------------------------------------------------------------------
# crear_nota: roles
# --------------------------------------------------------------------------
class CrearNotaRolesTest(BaseServiceTest):
    def test_enfermeria_no_registra_adendas(self):
        # CN-06a
        # Arrange
        paciente = self._paciente()
        original = self._consulta_registrada(paciente)
        # Act
        with self.assertRaises(ErrorDominio) as contexto:
            service.crear_nota(
                self.db, self.ctx_enfermeria, paciente.id, adenda(original.id)
            )
        # Assert
        self.assertEqual(403, contexto.exception.status_code)
        self.assertEqual("PROHIBIDO", contexto.exception.codigo)
        self.assertEqual(1, len(self._notas_guardadas(paciente)))

    def test_admision_no_registra_adendas(self):
        # CN-06a
        # Arrange
        paciente = self._paciente()
        original = self._consulta_registrada(paciente)
        # Act
        with self.assertRaises(ErrorDominio) as contexto:
            service.crear_nota(
                self.db, self.ctx_admision, paciente.id, adenda(original.id)
            )
        # Assert
        self.assertEqual(403, contexto.exception.status_code)
        self.assertEqual("PROHIBIDO", contexto.exception.codigo)
        self.assertEqual(1, len(self._notas_guardadas(paciente)))

    def test_rol_sin_permiso_para_el_tipo_de_nota_queda_auditado_como_denegado(self):
        # CN-08
        # Arrange
        paciente = self._paciente()
        # Act
        with self.assertRaises(ErrorDominio) as contexto:
            service.crear_nota(self.db, self.ctx_admision, paciente.id, enfermeria())
        # Assert
        self.assertEqual(403, contexto.exception.status_code)
        self.db.rollback()
        denegados = list(
            self.db.scalars(
                select(EventoAuditoria).where(
                    EventoAuditoria.resultado == "DENEGADO",
                    EventoAuditoria.usuario_id == self.ctx_admision.usuario_id,
                )
            )
        )
        self.assertEqual(1, len(denegados))

    def test_medico_autor_de_la_nota_registra_la_adenda(self):
        # CN-06a
        # Arrange
        paciente = self._paciente()
        original = self._consulta_registrada(paciente)
        # Act
        nota = service.crear_nota(
            self.db, self.ctx_medico, paciente.id, adenda(original.id)
        )
        # Assert
        self.assertEqual("ADENDA", nota.tipo)
        self.assertEqual(original.id, nota.nota_corregida_id)


# --------------------------------------------------------------------------
# crear_nota: errores de persistencia
# --------------------------------------------------------------------------
class CrearNotaErroresTest(BaseServiceTest):
    def test_violacion_de_clave_foranea_no_se_reporta_como_escritura_concurrente(self):
        # CN-01
        # Arrange
        paciente = self._paciente()
        cita = self._cita(paciente)
        con_referencia_inexistente = NotaCrear.model_construct(
            tipo=TipoNota.CONSULTA, cita_id=cita.id, nota_corregida_id=999999,
            motivo_consulta="Tos persistente", diagnosticos=[DX],
        )
        # Act
        with self.assertRaises(ErrorDominio) as contexto:
            service.crear_nota(
                self.db, self.ctx_medico, paciente.id, con_referencia_inexistente
            )
        # Assert
        self.assertNotEqual("ESCRITURA_CONCURRENTE", contexto.exception.codigo)
        self.assertIn(contexto.exception.status_code, (404, 422))
        self.assertEqual([], self._notas_guardadas(paciente))

    def test_escritura_concurrente_real_sigue_respondiendo_409(self):
        # CN-01
        # Arrange
        paciente = self._paciente()
        self._crear_enfermerias(paciente, 1)
        original = self.db.scalar
        llamadas = []

        def ultima_nota_desactualizada(*args, **kwargs):
            llamadas.append(1)
            if len(llamadas) == 1:
                return None  # otra transacción ya tomó la secuencia 1
            return original(*args, **kwargs)

        # Act
        with mock.patch.object(self.db, "scalar", side_effect=ultima_nota_desactualizada):
            with self.assertRaises(ErrorDominio) as contexto:
                service.crear_nota(
                    self.db, self.ctx_enfermeria, paciente.id, enfermeria()
                )
        # Assert
        self.assertEqual(409, contexto.exception.status_code)
        self.assertEqual("ESCRITURA_CONCURRENTE", contexto.exception.codigo)
        self.assertEqual(1, len(self._notas_guardadas(paciente)))

    def test_base_bloqueada_al_crear_nota_pide_reintentar_sin_persistir(self):
        # FR-10
        # Arrange
        paciente = self._paciente()
        eventos_antes = self._eventos_guardados()
        bloqueo = OperationalError(
            "INSERT INTO notas_clinicas", {}, Exception("database is locked")
        )
        # Act / Assert
        with mock.patch.object(self.db, "flush", side_effect=bloqueo):
            with self.assertRaises(ErrorDominio):
                service.crear_nota(
                    self.db, self.ctx_enfermeria, paciente.id, enfermeria()
                )
        self.assertEqual([], self._notas_guardadas(paciente))
        self.assertEqual(eventos_antes, self._eventos_guardados())


# --------------------------------------------------------------------------
# listar_notas
# --------------------------------------------------------------------------
class ListarNotasTest(BaseServiceTest):
    def _listar(self, paciente, tipo=None, desde=None, hasta=None, limit=50, offset=0):
        return service.listar_notas(
            self.db, self.ctx_medico, paciente.id, tipo, desde, hasta, limit, offset
        )

    def _listar_o_rechazo(self, paciente, **filtros):
        """Devuelve la lista, o None si el service rechazó la consulta."""
        try:
            return self._listar(paciente, **filtros)
        except RECHAZO_DE_RANGO + (TypeError,):
            return None

    def test_limit_y_offset_fuera_de_rango_se_rechazan(self):
        # FR-01
        casos = {"limit=0": dict(limit=0), "limit=-1": dict(limit=-1), "offset=-1": dict(offset=-1)}
        for nombre, filtros in casos.items():
            with self.subTest(caso=nombre):
                # Arrange
                paciente = self._paciente()
                # Act / Assert
                with self.assertRaises(RECHAZO_DE_RANGO):
                    self._listar(paciente, **filtros)

    def test_desde_mayor_que_hasta_se_rechaza(self):
        # FR-02
        # Arrange
        paciente = self._paciente()
        self._crear_enfermerias(paciente, 1)
        ahora = ahora_utc()
        # Act / Assert
        with self.assertRaises(RECHAZO_DE_RANGO):
            self._listar(paciente, desde=ahora + timedelta(days=1), hasta=ahora - timedelta(days=1))

    def test_desde_igual_a_hasta_es_un_rango_valido(self):
        # FR-02
        # Arrange
        paciente = self._paciente()
        instante = ahora_utc()
        # Act
        resultado = self._listar(paciente, desde=instante, hasta=instante)
        # Assert
        self.assertEqual([], resultado)

    def test_con_una_sola_fecha_no_hay_comparacion_que_rechazar(self):
        # FR-02
        # Arrange
        paciente = self._paciente()
        nota = self._crear_enfermerias(paciente, 1)[0]
        # Act
        solo_desde = self._listar(paciente, desde=nota.creada_en - timedelta(days=1))
        solo_hasta = self._listar(paciente, hasta=nota.creada_en + timedelta(days=1))
        # Assert
        self.assertEqual([nota.id], [n.id for n in solo_desde])
        self.assertEqual([nota.id], [n.id for n in solo_hasta])

    def test_fecha_con_zona_horaria_en_hasta_no_se_interpreta_como_utc_local(self):
        # FR-03
        # Arrange
        paciente = self._paciente()
        nota = self._crear_enfermerias(paciente, 1)[0]
        mismo_instante_en_utc_menos_5 = nota.creada_en.replace(tzinfo=timezone.utc).astimezone(
            timezone(timedelta(hours=-5))
        )
        # Act
        resultado = self._listar_o_rechazo(paciente, hasta=mismo_instante_en_utc_menos_5)
        # Assert: o se convierte a UTC y la nota entra, o se rechaza; nunca se malinterpreta
        if resultado is not None:
            self.assertIn(nota.id, [n.id for n in resultado])

    def test_fecha_con_zona_horaria_en_desde_no_se_interpreta_como_utc_local(self):
        # FR-03
        # Arrange
        paciente = self._paciente()
        nota = self._crear_enfermerias(paciente, 1)[0]
        una_hora_despues_en_utc_menos_5 = (
            (nota.creada_en + timedelta(hours=1))
            .replace(tzinfo=timezone.utc)
            .astimezone(timezone(timedelta(hours=-5)))
        )
        # Act
        resultado = self._listar_o_rechazo(paciente, desde=una_hora_despues_en_utc_menos_5)
        # Assert: o se convierte a UTC y la nota queda fuera, o se rechaza
        if resultado is not None:
            self.assertNotIn(nota.id, [n.id for n in resultado])

    def test_nota_con_creada_en_igual_a_desde_se_incluye(self):
        # FR-04
        # Arrange
        paciente = self._paciente()
        nota = self._crear_enfermerias(paciente, 1)[0]
        # Act
        resultado = self._listar(paciente, desde=nota.creada_en)
        # Assert
        self.assertEqual([nota.id], [n.id for n in resultado])

    def test_nota_con_creada_en_igual_a_hasta_se_incluye(self):
        # FR-04
        # Arrange
        paciente = self._paciente()
        nota = self._crear_enfermerias(paciente, 1)[0]
        # Act
        resultado = self._listar(paciente, hasta=nota.creada_en)
        # Assert
        self.assertEqual([nota.id], [n.id for n in resultado])

    def test_rango_de_un_solo_instante_incluye_la_nota_de_ese_instante(self):
        # FR-04
        # Arrange
        paciente = self._paciente()
        nota = self._crear_enfermerias(paciente, 1)[0]
        # Act
        resultado = self._listar(paciente, desde=nota.creada_en, hasta=nota.creada_en)
        # Assert
        self.assertEqual([nota.id], [n.id for n in resultado])

    def test_una_respuesta_nunca_trae_mas_de_50_notas(self):
        # FR-05a
        # Arrange
        paciente = self._paciente()
        self._crear_enfermerias(paciente, 51)
        # Act
        resultado = self._listar_o_rechazo(paciente, limit=200)
        # Assert: pedir más de 50 se rechaza o se recorta; nunca devuelve más de 50
        if resultado is not None:
            self.assertLessEqual(len(resultado), 50)

    def test_con_mas_de_50_notas_las_paginas_cubren_todo_sin_solapes_ni_huecos(self):
        # FR-05a
        # Arrange
        paciente = self._paciente()
        self._crear_enfermerias(paciente, 51)
        # Act
        primera = self._listar(paciente, limit=50, offset=0)
        segunda = self._listar(paciente, limit=50, offset=50)
        # Assert
        self.assertEqual(50, len(primera))
        self.assertEqual(
            list(range(51, 0, -1)), [n.secuencia for n in primera + segunda]
        )

    def test_base_bloqueada_al_listar_pide_reintentar_sin_persistir_la_auditoria(self):
        # FR-10
        # Arrange
        paciente = self._paciente()
        eventos_antes = self._eventos_guardados()
        bloqueo = OperationalError(
            "INSERT INTO eventos_auditoria", {}, Exception("database is locked")
        )
        # Act / Assert
        with mock.patch.object(self.db, "commit", side_effect=bloqueo):
            with self.assertRaises(ErrorDominio):
                self._listar(paciente)
        self.assertEqual(eventos_antes, self._eventos_guardados())


# --------------------------------------------------------------------------
# alergias_activas (las alergias se registran con registrar_alergia)
# --------------------------------------------------------------------------
class AlergiasActivasTest(BaseServiceTest):
    def _registrar(self, paciente, sustancia, reaccion=None):
        return service.registrar_alergia(
            self.db, self.ctx_medico, paciente.id,
            AlergiaCrear(sustancia=sustancia, reaccion=reaccion, severidad=Severidad.LEVE),
        )

    def test_sustancias_equivalentes_dejan_una_sola_alergia_activa(self):
        # EQ-01
        pares = (
            ("Penicilina", " penicilina "),
            ("Penicilina", "PENICILINA"),
            ("Ácido acetilsalicílico", "acido acetilsalicilico"),
            ("Ácido acetilsalicílico", "Acido   acetilsalicilico"),
        )
        for primera, segunda in pares:
            with self.subTest(primera=primera, segunda=segunda):
                # Arrange
                paciente = self._paciente()
                self._registrar(paciente, primera)
                # Act: rechazar el duplicado o fusionarlo cumplen el contrato
                try:
                    self._registrar(paciente, segunda)
                except ErrorDominio:
                    pass
                # Assert
                self.assertEqual(1, len(service.alergias_activas(self.db, paciente.id)))

    def test_sustancias_distintas_son_alergias_activas_independientes(self):
        # EQ-01
        # Arrange
        paciente = self._paciente()
        # Act
        self._registrar(paciente, "Penicilina")
        self._registrar(paciente, "Polen")
        # Assert
        activas = service.alergias_activas(self.db, paciente.id)
        self.assertEqual(["Penicilina", "Polen"], [a.sustancia for a in activas])

    def test_sustancia_en_blanco_o_de_un_caracter_util_no_queda_como_alergia_activa(self):
        # NV-01
        for sustancia in ("  ", " a"):
            with self.subTest(sustancia=sustancia):
                # Arrange
                paciente = self._paciente()
                # Act / Assert
                with self.assertRaises(RECHAZO_DE_VALIDACION):
                    self._registrar(paciente, sustancia)
                self.assertEqual([], service.alergias_activas(self.db, paciente.id))

    def test_reaccion_vacia_o_en_blanco_se_guarda_como_none(self):
        # NV-04
        for reaccion in ("", "   "):
            with self.subTest(reaccion=reaccion):
                # Arrange
                paciente = self._paciente()
                # Act
                self._registrar(paciente, "Penicilina", reaccion=reaccion)
                # Assert
                self.assertIsNone(service.alergias_activas(self.db, paciente.id)[0].reaccion)

    def test_reaccion_con_texto_se_conserva(self):
        # NV-04
        # Arrange
        paciente = self._paciente()
        # Act
        self._registrar(paciente, "Penicilina", reaccion="Urticaria")
        # Assert
        self.assertEqual("Urticaria", service.alergias_activas(self.db, paciente.id)[0].reaccion)


if __name__ == "__main__":
    unittest.main()

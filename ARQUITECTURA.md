# Arquitectura — API de Historias Clínicas (MVP)

API REST en **FastAPI** (Python 3.12) con **SQLite**, contenerizada con Docker. Sin frontend. Tests unitarios del service de historia clínica en `tests/`.

> **Contrato decidido, implementación pendiente.** Varias reglas de este documento ya reflejan decisiones tomadas en [FAILURE-MODES.md](FAILURE-MODES.md) (2026-12-15 y 2026-12-16) que el código **todavía no cumple**. Van marcadas con *(decidido)*. La sección 8 las reúne.

## 1. Estructura

```
medical-history/
├── app/
│   ├── main.py                 # Crea la app, registra routers, inicializa BD y admin inicial
│   ├── core/                   # Infraestructura compartida (sin lógica de negocio)
│   │   ├── config.py           #   Variables de entorno (pydantic-settings)
│   │   ├── database.py         #   Engine SQLite, sesión, triggers de inmutabilidad
│   │   ├── security.py         #   bcrypt + JWT
│   │   ├── contexto.py         #   Contexto = quién opera y desde qué IP
│   │   ├── deps.py             #   Autenticación y verificación de permisos (RBAC)
│   │   ├── errors.py           #   Formato uniforme de errores
│   │   └── fechas.py           #   Fechas siempre en UTC
│   └── domains/                # Un paquete por dominio
│       ├── usuarios/           #   Usuarios, login, roles y permisos
│       ├── pacientes/          #   Datos demográficos
│       ├── citas/              #   Agenda
│       ├── historia_clinica/   #   Notas, diagnósticos, alergias  (INMUTABLE)
│       ├── prescripcion/       #   Recetas                        (INMUTABLE)
│       └── auditoria/          #   Bitácora de accesos y cambios  (INMUTABLE)
├── tests/                      # Tests (pytest)
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .env.example
├── ARQUITECTURA.md
├── ENDPOINTS.md
└── FAILURE-MODES.md            # Modos de falla y decisiones de contrato
```

Cada dominio tiene las mismas capas:

| Archivo | Responsabilidad |
|---|---|
| `router.py` | Rutas HTTP, validación de entrada, permiso requerido. Sin lógica de negocio. |
| `schemas.py` | Modelos Pydantic de entrada/salida (contrato de la API). |
| `service.py` | Reglas de negocio y transacciones. Es lo único que otros dominios pueden invocar. |
| `models.py` | Tablas SQLAlchemy. |

### Dependencias entre dominios

```
usuarios ◄─── auditoria          (auditoria no depende de ningún otro dominio de negocio)
   ▲   ▲
   │   └──── pacientes ◄──── citas ◄──── historia_clinica ◄──── prescripcion
   └──────────────────────────────┘ (citas y notas usan usuarios/médicos)
```

Regla: un dominio solo usa el `service` de otro, nunca sus tablas directamente. Los puntos de contacto son:

- `citas` → `pacientes.obtener_activo`, `usuarios.obtener_medico_activo`.
- `historia_clinica` → `pacientes`, y `citas.marcar_atendida_en_transaccion` (una CONSULTA ligada a una cita la marca ATENDIDA en la **misma transacción**). *(decidido)* Toda CONSULTA exige `cita_id`, y la cita debe ser del médico que escribe, del mismo paciente y no futura. Una nota de ENFERMERIA no admite `cita_id`.
- `prescripcion` → `pacientes`, `historia_clinica.alergias_activas` y `obtener_nota`.
- Todos → `auditoria.registrar`.

## 2. Inmutabilidad de la historia clínica

La historia clínica es un registro legal: lo escrito no se altera ni se borra. Se aplica en **tres capas** para que no dependa de un solo punto:

1. **API:** `historia_clinica` y `prescripcion` no exponen `PUT`, `PATCH` ni `DELETE`. Solo alta y lectura.
2. **Base de datos:** triggers SQLite `BEFORE UPDATE` y `BEFORE DELETE` con `RAISE(ABORT)` sobre `notas_clinicas`, `diagnosticos`, `alergias`, `recetas`, `receta_items`, `receta_anulaciones` y `eventos_auditoria`. Ni un bug ni un `UPDATE` manual pasan. Se instalan automáticamente al crear cada tabla (`proteger_inmutable` en `core/database.py`).
3. **Criptográfica:** cada nota guarda `hash = SHA-256(hash_previo | contenido canónico)`, formando una cadena por paciente. Si alguien evade las capas anteriores (por ejemplo, desactivando el trigger con acceso directo al archivo), `GET /historia-clinica/pacientes/{id}/integridad` detecta la nota alterada, un hueco en la secuencia o una cadena rota.

### Cómo se corrige un error

| Situación | Mecanismo |
|---|---|
| Error en una nota | Se registra una nota tipo **ADENDA** que referencia la original (`nota_corregida_id`). Ambas se conservan; `GET /notas/{id}` devuelve la nota con sus adendas. *(decidido)* Solo un MEDICO registra adendas. |
| Diagnóstico equivocado | *(decidido, diseño pendiente)* Habrá un mecanismo de corrección que no modifica la nota original: la nota y su hash no cambian, el diagnóstico retractado deja de figurar entre los recientes del resumen, y la corrección queda con autor, fecha y auditoría. Hoy una ADENDA no admite diagnósticos. |
| Alergia registrada por error | Se agrega un registro de **anulación** (`anula_a_id`). La alergia original queda intacta en la base. *(decidido)* El listado de alergias solo devuelve las activas: no muestra las anuladas ni los registros de anulación. *(decidido, mecanismo pendiente)* Anular exige una confirmación explícita adicional; sin ella la alergia sigue activa. |
| Receta emitida por error | Se agrega un registro en `receta_anulaciones`. La receta pasa a estado `ANULADA` (calculado), sin tocar su contenido. |
| Datos demográficos del paciente | Son mutables (cambian de teléfono o domicilio), pero cada cambio queda auditado con valor anterior y nuevo. Los pacientes **no se borran**: se desactivan. |

### Concurrencia

Cada nota lleva `secuencia` por paciente con restricción `UNIQUE(paciente_id, secuencia)`. Si dos notas se escriben a la vez sobre la misma historia, una falla con `409 ESCRITURA_CONCURRENTE` en lugar de bifurcar la cadena.

*(decidido)* Si SQLite responde `database is locked`, la operación hace rollback y devuelve un error que pide reintentar, sin dejar nota, secuencia ni evento de auditoría. El reenvío de una nota se protege con una **clave de idempotencia**: la misma clave y el mismo contenido producen una sola nota. Los detalles de la clave están pendientes (ver FAILURE-MODES.md, EQ-07).

## 3. Seguridad

- **Autenticación:** OAuth2 *password flow* con JWT (HS256, vigencia configurable). Contraseñas con bcrypt.
- **Estado del usuario en cada request:** el token solo trae el id; el rol y el estado activo se leen de la BD en cada llamada. Desactivar a un usuario o cambiarle el rol surte efecto de inmediato.
- **RBAC con mínimo privilegio** (matriz en `domains/usuarios/roles.py`):

| Permiso | ADMIN | MEDICO | ENFERMERIA | ADMISION |
|---|:-:|:-:|:-:|:-:|
| usuarios:gestionar | ✔ | | | |
| auditoria:leer | ✔ | | | |
| pacientes:leer | ✔ | ✔ | ✔ | ✔ |
| pacientes:escribir | | | | ✔ |
| citas:leer | ✔ | ✔ | ✔ | ✔ |
| citas:gestionar | | ✔ | | ✔ |
| historia:leer | | ✔ | ✔ | |
| historia:escribir | | ✔ | ✔ | |
| prescripcion:leer | | ✔ | ✔ | |
| prescripcion:emitir (y anular) | | ✔ | | |

  Reglas adicionales dentro de historia clínica: solo `MEDICO` registra notas `CONSULTA`; `ENFERMERIA` registra notas de enfermería y alergias; solo el médico que emitió una receta puede anularla. *(decidido)* Solo `MEDICO` registra adendas, y un médico solo registra consultas sobre sus propias citas. Si el médico puede escribir notas de enfermería sigue pendiente (CN-06b).
- **El administrador no ve datos clínicos** (separación de funciones).
- **Respuestas uniformes de error** `{"codigo", "mensaje", "detalles"}`. El login no revela si el usuario existe (misma respuesta y tiempo similar).
- **Secretos por entorno:** la app no arranca sin `JWT_SECRET` (≥32 caracteres) ni `ADMIN_PASSWORD` (≥10). `.env` está en `.gitignore` y `.dockerignore`.
- **Contenedor** con usuario sin privilegios (`uid 10001`).

## 4. Auditoría

Tabla `eventos_auditoria` (append-only): fecha UTC, usuario, rol, IP, acción, recurso, `paciente_id`, resultado (`OK` | `FALLIDO` | `DENEGADO`) y detalle JSON.

Se registra:
- **Todas las lecturas** de datos de pacientes, citas, historia clínica y recetas (quién vio qué).
- **Todas las escrituras**, con los cambios (`[antes, después]`) en actualizaciones.
- **Logins** exitosos y fallidos, y **accesos denegados** (403).

El evento se guarda **en la misma transacción** que la operación: o se guardan ambos o ninguno.

*(decidido)* Si la verificación de integridad detecta una inconsistencia, el evento se guarda con un `resultado` distinto de `OK` (recomendado `FALLIDO`). El canal de la alerta está pendiente (CN-15).

## 5. Datos y transacciones

- SQLite en modo **WAL**, `foreign_keys=ON`, `busy_timeout=5000`.
- Un solo worker de uvicorn (SQLite admite un único escritor).
- Cada función de `service` es una unidad transaccional: hace `commit` al final; si lanza error, la sesión se descarta (rollback).
- Fechas en **UTC** (naive en BD); la API acepta fechas con zona y las convierte.
- Paginación con `limit`/`offset` en los listados. *(decidido)* El listado de notas nunca devuelve más de 50 por respuesta (hoy el router permite hasta 200). El `creada_en` de las notas se guarda sin microsegundos (truncado a segundos), sin cambiar el formato canónico del hash.

## 6. Contenedores

- `Dockerfile`: `python:3.12-slim`, instala `requirements.txt`, ejecuta uvicorn con `HEALTHCHECK` sobre `/health`.
- `docker-compose.yml`: servicio `api` en el puerto **8000**, variables desde `.env`, y volumen nombrado `db_data` montado en `/data` (ahí vive `medical_history.db`; los datos sobreviven a recrear el contenedor).

### Puesta en marcha

```powershell
Copy-Item .env.example .env      # y editar JWT_SECRET y ADMIN_PASSWORD
docker compose up -d --build
```

- Documentación interactiva (Swagger): http://localhost:8000/docs
- Al primer arranque se crea el usuario `ADMIN` con las credenciales de `.env`. Con él se crean los demás usuarios.

Variables de entorno:

| Variable | Obligatoria | Descripción |
|---|:-:|---|
| `JWT_SECRET` | ✔ | Secreto de firma, mínimo 32 caracteres. |
| `ADMIN_PASSWORD` | ✔ | Clave del admin inicial, 10–72 caracteres. |
| `ADMIN_USERNAME` | | Por defecto `admin`. |
| `ACCESS_TOKEN_MINUTES` | | Vigencia del token, por defecto 60. |
| `DATABASE_URL` | | En Docker: `sqlite:////data/medical_history.db`. |

## 7. Limitaciones conocidas del MVP

- **Sin migraciones** (Alembic): las tablas se crean con `create_all`. Cambios de esquema sobre una BD existente requerirán migraciones, que además deberán recrear los triggers.
- **Alerta de alergias por coincidencia de texto**, no por catálogo de principios activos ni equivalencias (ej. "amoxicilina" vs. "penicilinas").
- **Sin límite de intentos de login** ni revocación de tokens individuales (se mitiga desactivando al usuario).
- **Sin acceso de emergencia ("break the glass")**, ni consentimiento del paciente, ni control de "paciente asignado" al médico: cualquier médico puede ver cualquier historia (queda auditado).
- **Sin firma digital** de notas; el hash garantiza detección de alteración, no no-repudio.
- **El hash no impide que alguien con acceso total al archivo reescriba la cadena completa.** Para eso haría falta anclar periódicamente el último hash fuera de la BD.
- **Cifrado en reposo** de la base no incluido (se puede delegar al volumen/disco).
- SQLite limita la escritura concurrente; para producción multiusuario conviene migrar a PostgreSQL (los `service` no dependen de SQLite, salvo los triggers).
- Catálogo CIE-10: solo se valida el **formato** del código, no su existencia. *(decidido)* El formato acepta los códigos U00–U85.

## 8. Contrato decidido pendiente de implementar

Estas decisiones están confirmadas en [FAILURE-MODES.md](FAILURE-MODES.md) y el código actual aún no las cumple. Los detalles de diseño que quedan abiertos están en la sección "Pendientes que siguen abiertos" de ese documento.

| Tema | Regla decidida |
|---|---|
| Listado de notas | `desde` no puede ser mayor que `hasta`. Los extremos son inclusivos. Máximo 50 notas por respuesta. |
| Notas | `creada_en` sin microsegundos. Diagnósticos duplicados en una nota se rechazan. Signos vitales con diastólica mayor que la sistólica se rechazan. |
| Citas | CONSULTA exige cita propia y no futura. ENFERMERIA no admite `cita_id`. |
| Roles | Solo `MEDICO` registra adendas. |
| Alergias | Se normaliza la sustancia (mayúsculas, acentos, espacios) para evitar duplicados activos. `reaccion` vacía se guarda como `None`. El listado no muestra anuladas. Anular exige doble confirmación. |
| Diagnósticos | CIE-10 acepta U00–U85. El resumen muestra los de las 5 últimas consultas y no deduplica. Habrá un mecanismo de corrección. |
| Integridad | La verificación también cubre alergias, referencias de adendas y la monotonía no decreciente de `creada_en`. Una inconsistencia deja la auditoría con `resultado` distinto de `OK`. |
| Errores | `database is locked` pide reintentar. |
| Idempotencia | El reenvío de una nota con la misma clave no duplica la nota. |

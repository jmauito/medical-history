# Endpoints expuestos

Base: `http://localhost:8000` · Swagger interactivo: `/docs` · OpenAPI: `/openapi.json`

## Convenciones

- **Autenticación:** `Authorization: Bearer <token>`, obtenido en `POST /auth/login`. Todos los endpoints la exigen salvo `/auth/login` y `/health`.
- **Permiso:** columna *Permiso* → ver matriz por rol al final de este documento.
- **Fechas:** ISO 8601, en UTC. Si se envían sin zona horaria se interpretan como UTC.
- **Paginación:** `limit` (por defecto 50, máx. 200; 500 en auditoría) y `offset`.
- **Errores:** siempre `{"codigo": "...", "mensaje": "...", "detalles": ...}`.

| HTTP | Significado |
|---|---|
| 401 | Sin token, token inválido/expirado, usuario inactivo, credenciales incorrectas |
| 403 | El rol no tiene el permiso (queda auditado como `ACCESO_DENEGADO`) |
| 404 | Recurso inexistente |
| 405 | Método no existe (p. ej. `PUT`/`DELETE` sobre historia clínica: es inmutable) |
| 409 | Conflicto: duplicado, solape de horario, transición inválida, alerta de alergia |
| 422 | Validación de datos o regla de negocio |

---

## Sistema

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/health` | Estado del servicio (sin autenticación). |

## Autenticación — `/auth`

| Método | Ruta | Permiso | Descripción |
|---|---|---|---|
| POST | `/auth/login` | público | Formulario `application/x-www-form-urlencoded` con `username` y `password`. Devuelve `{access_token, token_type, expires_in}`. Errores: `401 CREDENCIALES_INVALIDAS`. |
| GET | `/auth/me` | autenticado | Datos del usuario actual. |
| POST | `/auth/cambiar-password` | autenticado | Body `{password_actual, password_nueva}` (10–72 caracteres). `204`. |

## Usuarios y roles

| Método | Ruta | Permiso | Descripción |
|---|---|---|---|
| GET | `/roles` | autenticado | Roles y sus permisos. |
| GET | `/usuarios/medicos` | `citas:leer` | Médicos activos (`id`, `nombre_completo`, `especialidad`) para agendar. |
| POST | `/usuarios` | `usuarios:gestionar` | Crea usuario. Body: `username`, `nombre_completo`, `email?`, `password`, `rol` (`ADMIN`\|`MEDICO`\|`ENFERMERIA`\|`ADMISION`), `especialidad?`, `registro_profesional?` (obligatorio si `MEDICO`). `201`. Errores: `409 USERNAME_DUPLICADO` / `EMAIL_DUPLICADO`. |
| GET | `/usuarios` | `usuarios:gestionar` | Filtros: `rol`, `activo`, `limit`, `offset`. |
| GET | `/usuarios/{usuario_id}` | `usuarios:gestionar` | Detalle. |
| PATCH | `/usuarios/{usuario_id}` | `usuarios:gestionar` | Actualiza `nombre_completo`, `email`, `rol`, `especialidad`, `registro_profesional`. No permite cambiar el propio rol. |
| POST | `/usuarios/{usuario_id}/activar` | `usuarios:gestionar` | Reactiva. |
| POST | `/usuarios/{usuario_id}/desactivar` | `usuarios:gestionar` | Desactiva (no se borra). Invalida sus sesiones al instante. No puede desactivarse a sí mismo. |
| POST | `/usuarios/{usuario_id}/resetear-password` | `usuarios:gestionar` | Body `{password_nueva}`. `204`. |

## Pacientes — `/pacientes`

| Método | Ruta | Permiso | Descripción |
|---|---|---|---|
| POST | `/pacientes` | `pacientes:escribir` | Registra paciente. Body: `tipo_documento` (`CEDULA`\|`PASAPORTE`\|`OTRO`), `numero_documento`, `nombres`, `apellidos`, `fecha_nacimiento`, `sexo` (`M`\|`F`\|`O`), `telefono?`, `email?`, `direccion?`, `contacto_emergencia_nombre?`, `contacto_emergencia_telefono?`. `201`. Error: `409 PACIENTE_DUPLICADO` (mismo documento). El `numero_historia` (`HC-000001`) se asigna solo. |
| GET | `/pacientes` | `pacientes:leer` | Búsqueda. Filtros: `q` (nombre, apellido o documento; mín. 2 caracteres), `activo`. |
| GET | `/pacientes/{paciente_id}` | `pacientes:leer` | Detalle. |
| PATCH | `/pacientes/{paciente_id}` | `pacientes:escribir` | Actualiza datos demográficos (no el documento). Los cambios quedan auditados con valor anterior y nuevo. |
| POST | `/pacientes/{paciente_id}/desactivar` | `pacientes:escribir` | Desactiva (no existe borrado). |
| POST | `/pacientes/{paciente_id}/activar` | `pacientes:escribir` | Reactiva. |

## Citas — `/citas`

Estados: `PROGRAMADA` → `CONFIRMADA` → `ATENDIDA`; también `CANCELADA` y `NO_ASISTIO`. `ATENDIDA` se asigna automáticamente al registrar una nota `CONSULTA` ligada a la cita.

| Método | Ruta | Permiso | Descripción |
|---|---|---|---|
| POST | `/citas` | `citas:gestionar` | Agenda. Body: `paciente_id`, `medico_id`, `inicio`, `fin` (máx. 8 h, futuro), `motivo?`. `201`. Errores: `409 MEDICO_OCUPADO` / `PACIENTE_OCUPADO` (solape), `422 FECHA_PASADA` / `MEDICO_INVALIDO` / `PACIENTE_INACTIVO`. |
| GET | `/citas` | `citas:leer` | Filtros: `paciente_id`, `medico_id`, `estado`, `desde`, `hasta`. Orden por inicio. |
| GET | `/citas/{cita_id}` | `citas:leer` | Detalle. |
| POST | `/citas/{cita_id}/confirmar` | `citas:gestionar` | `PROGRAMADA` → `CONFIRMADA`. |
| POST | `/citas/{cita_id}/cancelar` | `citas:gestionar` | Body `{motivo}` (mín. 5 caracteres). |
| POST | `/citas/{cita_id}/no-asistio` | `citas:gestionar` | Marca inasistencia. |
| POST | `/citas/{cita_id}/reprogramar` | `citas:gestionar` | Body `{inicio, fin}`. Vuelve a `PROGRAMADA`. Revalida solapes. |

Transición no permitida → `409 TRANSICION_INVALIDA`.

## Historia clínica — `/historia-clinica`  (inmutable)

> No existen `PUT`, `PATCH` ni `DELETE`. Las correcciones se hacen con **adendas**; las alergias se **anulan** con un registro nuevo.

| Método | Ruta | Permiso | Descripción |
|---|---|---|---|
| GET | `/historia-clinica/pacientes/{paciente_id}` | `historia:leer` | Resumen: total de notas, última nota, alergias activas y diagnósticos de las 3 últimas consultas. |
| POST | `/historia-clinica/pacientes/{paciente_id}/notas` | `historia:escribir` | Registra una nota (ver abajo). `201`. |
| GET | `/historia-clinica/pacientes/{paciente_id}/notas` | `historia:leer` | Notas, más recientes primero. Filtros: `tipo`, `desde`, `hasta`. |
| GET | `/historia-clinica/notas/{nota_id}` | `historia:leer` | Nota con sus `adendas`. |
| GET | `/historia-clinica/pacientes/{paciente_id}/integridad` | `historia:leer` | Recalcula la cadena de hashes. Devuelve `{integro, notas_verificadas, primera_inconsistencia}`. |
| POST | `/historia-clinica/pacientes/{paciente_id}/alergias` | `historia:escribir` | Body: `sustancia`, `reaccion?`, `severidad` (`LEVE`\|`MODERADA`\|`SEVERA`). `201`. |
| GET | `/historia-clinica/pacientes/{paciente_id}/alergias` | `historia:leer` | Alergias vigentes. `?incluir_anuladas=true` para ver también las anuladas y sus anulaciones. |
| POST | `/historia-clinica/alergias/{alergia_id}/anular` | `historia:escribir` | Body `{motivo}`. Agrega un registro de anulación; el original no se modifica. `201`. Error: `409 ALERGIA_YA_ANULADA`. |

### Cuerpo de `POST .../notas`

| Campo | Descripción |
|---|---|
| `tipo` | `CONSULTA` (solo rol MEDICO) · `ENFERMERIA` (MEDICO o ENFERMERIA) · `ADENDA` (MEDICO o ENFERMERIA) |
| `cita_id?` | Cita que se atiende. En `CONSULTA` la marca `ATENDIDA`. |
| `nota_corregida_id` | Solo `ADENDA`: nota original (no puede ser otra adenda) |
| `motivo_consulta`, `subjetivo`, `objetivo`, `evaluacion`, `plan` | Texto (formato SOAP) |
| `signos_vitales?` | `temperatura_c`, `frecuencia_cardiaca`, `frecuencia_respiratoria`, `presion_sistolica`, `presion_diastolica`, `saturacion_o2`, `peso_kg`, `talla_cm`, `glucosa_mg_dl` |
| `diagnosticos[]` | `codigo_cie10` (ej. `J06.9`), `descripcion`, `tipo` (`PRESUNTIVO`\|`DEFINITIVO`) |

Reglas por tipo:

| Tipo | Obligatorio | No permitido |
|---|---|---|
| `CONSULTA` | `motivo_consulta` y ≥ 1 diagnóstico | `nota_corregida_id` |
| `ENFERMERIA` | texto o signos vitales | diagnósticos, `nota_corregida_id` |
| `ADENDA` | `nota_corregida_id` y texto | diagnósticos, signos vitales, `cita_id` |

La respuesta incluye `secuencia`, `creada_en`, `hash_previo` y `hash` (cadena de integridad). Errores: `403` (rol sin permiso para ese tipo), `409 ESCRITURA_CONCURRENTE`, `409 TRANSICION_INVALIDA` (cita ya atendida/cancelada), `422 PACIENTE_INACTIVO`, `422 NOTA_INVALIDA`, `422 CITA_AJENA`.

## Prescripción — `/prescripciones`  (inmutable)

| Método | Ruta | Permiso | Descripción |
|---|---|---|---|
| POST | `/prescripciones` | `prescripcion:emitir` | Emite receta. `201`. |
| GET | `/prescripciones` | `prescripcion:leer` | Filtros: `paciente_id`, `medico_id`, `estado` (`EMITIDA`\|`ANULADA`). |
| GET | `/prescripciones/{receta_id}` | `prescripcion:leer` | Detalle con ítems y, si aplica, la anulación. |
| POST | `/prescripciones/{receta_id}/anular` | `prescripcion:emitir` | Body `{motivo}`. Solo el médico que la emitió. La receta no se modifica; se agrega la anulación. Error: `409 RECETA_YA_ANULADA`. |

### Cuerpo de `POST /prescripciones`

| Campo | Descripción |
|---|---|
| `paciente_id` | Paciente activo |
| `nota_id?` | Nota `CONSULTA` del mismo paciente a la que se asocia |
| `items[]` (1–20) | `medicamento`, `concentracion?`, `via` (`ORAL`, `INTRAVENOSA`, `INTRAMUSCULAR`, `SUBCUTANEA`, `TOPICA`, `INHALATORIA`, `OFTALMICA`, `OTRA`), `dosis`, `frecuencia`, `duracion_dias` (1–365), `cantidad`, `indicaciones?` |
| `observaciones?` | Texto libre |
| `confirmar_alergia?` | `true` para emitir pese a una alerta de alergia |
| `justificacion_alergia?` | Obligatoria (≥ 10 caracteres) si `confirmar_alergia=true` |

**Alerta de alergia:** si un medicamento coincide con una alergia activa del paciente y no se confirma, responde `409 ALERTA_ALERGIA` con `detalles.conflictos[]` (`medicamento`, `alergia_id`, `sustancia`, `severidad`). Si se confirma con justificación, la receta se emite con `alerta_alergia_ignorada: true` y la justificación queda guardada y auditada.

La respuesta incluye `codigo` (`RX-00000001`) y `estado` (`EMITIDA` | `ANULADA`).

## Auditoría — `/auditoria`

| Método | Ruta | Permiso | Descripción |
|---|---|---|---|
| GET | `/auditoria/eventos` | `auditoria:leer` | Más recientes primero. Filtros: `usuario_id`, `paciente_id`, `accion`, `recurso_tipo`, `resultado` (`OK`\|`FALLIDO`\|`DENEGADO`), `desde`, `hasta`, `limit` (máx. 500), `offset`. |
| GET | `/auditoria/eventos/{evento_id}` | `auditoria:leer` | Detalle de un evento. |

Para saber quién accedió a la historia de un paciente: `GET /auditoria/eventos?paciente_id=<id>`.

Acciones registradas: `LOGIN`, `ACCESO_DENEGADO`, `CREAR`, `LEER`, `BUSCAR`, `ACTUALIZAR`, `ACTIVAR`, `DESACTIVAR`, `ANULAR`, `REPROGRAMAR`, `CITA_CONFIRMADA`, `CITA_CANCELADA`, `CITA_NO_ASISTIO`, `CAMBIAR_PASSWORD`, `RESETEAR_PASSWORD`, `VERIFICAR_INTEGRIDAD`.

---

## Matriz de permisos por rol

| Permiso | ADMIN | MEDICO | ENFERMERIA | ADMISION |
|---|:-:|:-:|:-:|:-:|
| `usuarios:gestionar` | ✔ | | | |
| `auditoria:leer` | ✔ | | | |
| `pacientes:leer` | ✔ | ✔ | ✔ | ✔ |
| `pacientes:escribir` | | | | ✔ |
| `citas:leer` | ✔ | ✔ | ✔ | ✔ |
| `citas:gestionar` | | ✔ | | ✔ |
| `historia:leer` | | ✔ | ✔ | |
| `historia:escribir` | | ✔ | ✔ | |
| `prescripcion:leer` | | ✔ | ✔ | |
| `prescripcion:emitir` | | ✔ | | |

## Ejemplo rápido

```powershell
# 1. Login (el admin inicial está definido en .env)
curl -s -X POST http://localhost:8000/auth/login -d "username=admin" -d "password=<ADMIN_PASSWORD>"

# 2. Usar el token
curl -s http://localhost:8000/auth/me -H "Authorization: Bearer <access_token>"
```

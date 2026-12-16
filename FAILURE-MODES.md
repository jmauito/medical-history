# Modos de falla — `app/domains/historia_clinica/service.py`

Análisis de modos de falla agrupados por **frontera**, **equivalencia**, **null/vacío** y **contrato de negocio**. Creado el 2026-12-15 y actualizado el 2026-12-16 con las decisiones humanas de dos rondas (ver la sección "Decisiones").

**Método.** Se leyó `service.py` y se cruzó con `router.py`, `schemas.py` y `ARQUITECTURA.md`. Los casos marcados con ✔ se ejecutaron con un script desechable fuera del repositorio. Los demás salen de leer el código y están marcados como "lectura". No se asumió que la implementación actual sea correcta.

**Estado del contrato.**
- **Confirmado:** lo respaldan `ARQUITECTURA.md`, un comentario del código, un schema o una decisión humana. **(R1)** y **(R2)** indican la ronda de decisiones (2026-12-15 y 2026-12-16).
- **Confirmado (principio):** se decidió el objetivo, pero quedan detalles de diseño abiertos. Los detalles se listan en la misma celda y en "Pendientes que siguen abiertos".
- **Pendiente:** no se puede inferir el contrato. El comportamiento actual **no** debe tomarse como especificación.
- En las filas confirmadas por decisión, la columna "Comportamiento actual" conserva lo observado, aunque contradiga la decisión. La decisión manda.

**Riesgo:** Alto / Medio / Bajo.

## 1. Frontera (FR)

| ID | Riesgo | Entrada | Comportamiento actual | Contrato recomendado | Estado | Relevancia clínica |
|---|---|---|---|---|---|---|
| FR-01 | Medio (bajo por HTTP) | `listar_notas` llamado directo con `limit=-1`, `limit=0` u `offset=-1` | ✔ `-1` devolvió todo (en SQLite `LIMIT -1` no tiene tope; con 3 filas no se distingue de un límite normal). `0` devolvió `[]` y `offset=-1` se trató como 0 | El service rechaza `limit` fuera de 1–50 y `offset` < 0 | Confirmado. El tope pasa de 200 a 50 por FR-05a. Hoy el router impone 1–200 y el service no valida | Se expone la historia completa de golpe, más de lo necesario para una consulta |
| FR-02 | Bajo | `desde > hasta` | ✔ Lista vacía sin error | Rechazar con error de validación. `desde == hasta` es válido. Con una sola fecha no hay chequeo. La comparación se hace después de normalizar a UTC. Status y código por fijar (recomendado 422) | **Confirmado (R1).** El comportamiento actual la contradice | El clínico puede concluir que no hay notas en un rango que en realidad es inválido |
| FR-03 | Medio | `desde` o `hasta` con zona horaria, directo al service | ✔ Se compara el reloj local como si fuera UTC: `hasta=ahora-05:00` devolvió 0 notas | Convertir a UTC naive en el service, o exigir naive UTC | Confirmado: `fechas.py` dice que todo es UTC y el router convierte | La ventana de revisión se desplaza y quedan fuera notas relevantes |
| FR-04 | Bajo | Nota con `creada_en` exactamente igual a `desde` o `hasta` | Ambos extremos son inclusivos (lectura) | Intervalo cerrado `[desde, hasta]`: se incluye la nota cuyo `creada_en` es igual a cualquiera de los extremos | **Confirmado (R1).** El código actual ya lo cumple | Una nota en el borde no puede omitirse ni contarse dos veces al revisar por periodos |
| FR-05a | Medio | `listar_notas` de una historia con más de 50 notas | El service no limita. El router permite hasta 200 (lectura) | Una respuesta nunca trae más de 50 notas. Tamaño por defecto 50. El resto se obtiene con `offset`, con páginas ordenadas, sin solapes y sin huecos. Detalle abierto: `limit > 50` se rechaza o se recorta (recomendado rechazar) | **Confirmado (R1)** para el listado. Detalle abierto: `limit > 50` | Evita volcar historias completas en una consulta |
| FR-05b | Medio | Historia con miles de notas, en `verificar_integridad` | Carga todas en memoria en una sola request, sin tope (lectura) | Procesar por lotes o fijar un máximo | Pendiente. La decisión de R1 trata del listado, no de la verificación | Las historias más largas (pacientes crónicos) serían las que no se pueden verificar |
| FR-06 | **Alto** | Borrar las últimas k notas de una historia | ✔ `integro=True`, `notas_verificadas=2` (de 3). No hay hueco que detectar | Anclar fuera de la tabla el hash de cabeza o un contador de notas | Objetivo confirmado (ARQUITECTURA §2 promete detectar alteración). Mecanismo pendiente | La historia puede perder su tramo más reciente sin detección: se decide con información incompleta y se pierde valor probatorio |
| FR-07 | Medio | Cadena rota en la nota 1 de 3 | ✔ Reporta `notas_verificadas=3` aunque solo verificó 1 (`len(notas)`). El audit guarda el mismo número | Contar solo las verificadas hasta la falla, o renombrar el campo | Pendiente (qué significa el campo) | Quien audita cree que se revisó toda la historia, y el alcance real queda oculto |
| FR-08 | Medio | Base de datos cuyo `DATETIME` no guarda microsegundos | El hash usa `%f`. Si el motor trunca, la verificación daría falsos positivos masivos (lectura, no ejecutado). ARQUITECTURA afirma que el service no depende de SQLite | El `creada_en` de las notas se trunca a segundos (no se redondea) antes de guardarlo y de calcular el hash. El formato canónico del hash no cambia (sigue mostrando `.000000`), para que los hashes ya guardados sigan verificando. Alcance: solo notas | **Confirmado (R2)** | Tras una migración, toda historia aparecería "alterada" y se perdería la confianza en el control |
| FR-09 | Medio | Presión diastólica mayor que la sistólica | Se acepta; solo hay rangos individuales en el schema (lectura) | Rechazar con error de validación si vienen ambas y `presion_diastolica > presion_sistolica`. Aplica a CONSULTA y ENFERMERIA. Si viene solo una, no hay chequeo | **Confirmado (R2)** | Valores imposibles quedan inmutables y pueden influir en decisiones posteriores |
| FR-09b | Medio | Diastólica == sistólica; FC=0; SpO₂=0; temperatura 25; otras combinaciones (peso y talla) | Se aceptan (lectura) | Definir qué valores límite y qué combinaciones son incoherentes | Pendiente (decisión clínica). La decisión de R2 no los define | Los mismos riesgos que FR-09 para el resto de combinaciones |
| FR-10 | Medio | Dos escrituras simultáneas con SQLite ocupado más de 5 s | El `except` solo captura `IntegrityError`. Un `OperationalError: database is locked` llegaría como 500 (lectura, no ejecutado) | Rollback y error explícito que pide reintentar. Sin nota, secuencia ni auditoría persistidas. Solo se mapea `database is locked`; otros `OperationalError` no cambian. Alcance: toda escritura del módulo, incluidas las lecturas que confirman auditoría. Status y código por fijar (recomendado 503 con `Retry-After` y código propio) | **Confirmado (R2)** | El médico sabe que la nota no se guardó y puede reenviarla |

## 2. Equivalencia (EQ)

| ID | Riesgo | Entrada | Comportamiento actual | Contrato recomendado | Estado | Relevancia clínica |
|---|---|---|---|---|---|---|
| EQ-01 | Medio | "Penicilina" y "penicilina " como alergias del mismo paciente | Se aceptan ambas como activas. Anular una deja la otra vigente (lectura) | Dos sustancias son la misma si coinciden tras casefold, quitar acentos y espacios (recorte y colapso de espacios internos). Se compara solo contra las alergias activas del mismo paciente, así que volver a registrar una anulada es válido. Invariante: queda una sola alergia activa. Detalle abierto: rechazar o fusionar (recomendado rechazar con conflicto, por ejemplo `ALERGIA_DUPLICADA`) | **Confirmado (R2)** para la normalización. Rechazar o fusionar sigue pendiente | Tras "anular" la alergia, el paciente no debe seguir figurando alérgico por un duplicado con otra grafía |
| EQ-02 | Medio | "amoxicilina" frente a "penicilinas" | El cruce de prescripción es por texto simple | Catálogo de principios activos | Confirmado como limitación conocida (ARQUITECTURA §7) | Una alergia a una familia no alerta ante un fármaco de la misma familia |
| EQ-03 | Medio | Diagnóstico `U07.1` (COVID-19) | ✔ Se rechaza: el regex excluye la letra U | `codigo_cie10` acepta U00–U85, con o sin subcódigo (`U07.1`, `U07.2`). Detalle abierto: U86–U99 (recomendado rechazar por coherencia con el rango). Sigue siendo validación de formato | **Confirmado (R2).** El comportamiento actual la contradice | No se puede registrar un diagnóstico real y la historia queda incompleta |
| EQ-04 | Medio | `J00` con descripción "Fractura de fémur" | ✔ Se acepta. Solo se valida el formato del código | Validar contra un catálogo CIE-10 | Confirmado como limitación (§7). Pendiente si el catálogo entra | Código y descripción pueden contradecirse en un registro legal inmutable |
| EQ-05 | Bajo | El mismo diagnóstico dos veces en una nota | ✔ Se guardan ambos | Rechazar con error de validación una nota con el mismo `codigo_cie10` más de una vez (comparado ya normalizado). Detalle abierto: el mismo código con distinto `tipo` o descripción (con el código como clave, se rechazaría) | **Confirmado (R2).** El comportamiento actual la contradice | Ruido en un registro que no se puede limpiar. Además, con EQ-06, un código repetido en el resumen viene siempre de consultas distintas |
| EQ-06 | Bajo | El mismo diagnóstico en varias de las consultas recientes | `resumen` lo repite sin deduplicar (lectura) | No deduplicar: una aparición por consulta dentro de la ventana de CN-14 | **Confirmado (R2).** El comportamiento actual ya lo cumple | La repetición indica que el paciente no mejora y no debe esconderse |
| EQ-07 | **Alto** | Reintento del cliente (doble envío) de una nota | Se crean dos notas idénticas con secuencias consecutivas. Solo se frena si es CONSULTA con cita, porque la segunda falla con `TRANSICION_INVALIDA` (lectura) | Clave de idempotencia. Misma clave y mismo contenido: una sola nota, la segunda respuesta devuelve la original (misma secuencia y hash) sin un segundo evento `CREAR`. Claves distintas: notas distintas. La búsqueda de la clave va antes de las reglas de negocio. Detalles abiertos: nombre y lugar de la clave, alcance, vigencia, si es obligatoria, misma clave con distinto contenido (recomendado 409 o 422), almacenamiento (tabla nueva) | **Confirmado (principio) (R2).** Los detalles siguen pendientes | Notas duplicadas en un registro que no se puede borrar; pueden leerse como dos eventos o dos indicaciones |

## 3. Null / vacío (NV)

| ID | Riesgo | Entrada | Comportamiento actual | Contrato recomendado | Estado | Relevancia clínica |
|---|---|---|---|---|---|---|
| NV-01 | **Alto** | Alergia con `sustancia="  "` o `" a"` | ✔ Se guardan `''` y `'a'`: el schema valida el largo antes del `strip()`. Un `''` queda inmutable y `prescripcion/service.py:26` hace `sustancia in medicamento`. `'' in x` siempre es True, así que probablemente marcaría toda receta como alérgica (inferencia: no se leyó qué hace con la coincidencia) | Exigir 2 o más caracteres después del `strip()` | Confirmado (el schema declara `min_length=2`) | Una alergia sin nombre es inútil, y la alerta de prescripción puede saturarse con falsos positivos o dejar de ser confiable |
| NV-02 | **Alto** | Adenda con `plan="   "`, o consulta con `motivo_consulta="   "` | ✔ Pasan el "requiere texto" y quedan guardadas para siempre | Exigir texto no vacío después del `strip()` | Regla confirmada. Falta decidir si se guarda recortado (el hash cubre el texto guardado) | Una nota sin contenido clínico queda permanente en un registro legal |
| NV-03 | Medio | `anular_alergia` con `motivo="      "` | ✔ Se acepta. El service no valida el motivo | Mínimo de 5 caracteres no vacíos | Confirmado (`AlergiaAnular` pide `min_length=5`) | Se retira una alergia sin justificación rastreable |
| NV-04 | Bajo | `reaccion=""` o solo espacios en una alergia | Se guarda tal cual. `None` y `""` quedan como valores distintos (lectura) | `reaccion` vacía o solo espacios se guarda como `None`. Un texto con contenido se conserva. Alcance: la `reaccion` de las alergias | **Confirmado (R2)** | Un solo valor para "sin dato" simplifica leer y filtrar |
| NV-05 | Medio | CONSULTA sin `cita_id` | Se acepta (lectura) | La CONSULTA exige `cita_id`; sin él, error de validación. Con CN-03 y CN-04, la cita debe ser del médico, del mismo paciente y no futura. Consecuencia aceptada: no se registran como consulta las atenciones de urgencia o sin agenda | **Confirmado (R2).** El comportamiento actual la contradice | Todo encuentro queda trazado a la agenda |
| NV-06 | Bajo | ADENDA con `nota_corregida_id=None` llamada directo | ✔ Da 422 `NOTA_INVALIDA`, con un warning de SQLAlchemy por `db.get(..., None)` | Validar explícitamente antes del `get` | Confirmado (el schema ya lo exige) | Sin impacto clínico; es robustez |

## 4. Contrato de negocio (CN)

| ID | Riesgo | Entrada | Comportamiento actual | Contrato recomendado | Estado | Relevancia clínica |
|---|---|---|---|---|---|---|
| CN-01 | **Alto** | Cualquier violación de FK al guardar una nota. Ejemplo: CONSULTA con `nota_corregida_id` inexistente construida con `model_construct` | ✔ Responde `409 ESCRITURA_CONCURRENTE`. El `except IntegrityError` trata cualquier error de integridad como concurrencia. El ejemplo anterior (ENFERMERIA con `cita_id=999`) ya no es alcanzable por CN-02 | Distinguir `UNIQUE(paciente_id, secuencia)` de una FK. La FK debe dar 404 o 422 | Confirmado (§2 reserva ese código para concurrencia) | El clínico recibe un diagnóstico falso, reintenta sin éxito y puede acabar duplicando notas |
| CN-02 | Medio | ENFERMERIA con `cita_id` (de cualquier cita) | ✔ Se acepta y queda enlazada. Solo CONSULTA valida la pertenencia | Una nota ENFERMERIA con `cita_id` distinto de `None` se rechaza con error de validación. No se crea la nota, no se consume secuencia y no se toca ninguna cita. ENFERMERIA sin `cita_id`, CONSULTA y ADENDA no cambian. Capa recomendada: el schema | **Confirmado (R1, reafirmado en R2).** El comportamiento actual la contradice | Una nota de enfermería no cierra citas, y enlazarla a la cita de otro paciente contamina dos historias |
| CN-03 | **Alto** | Médico A registra CONSULTA sobre una cita del médico B | ✔ Se acepta y la cita queda `ATENDIDA` | Se rechaza si `cita.medico_id != ctx.usuario_id`. No se crea la nota, la cita no cambia y no se consume secuencia. Status y código por fijar (recomendado 403 con un código distinto de `CITA_AJENA`) | **Confirmado (R1).** El comportamiento actual la contradice | El encuentro queda a nombre del profesional que atendió, por responsabilidad médica |
| CN-04 | Medio | CONSULTA sobre una cita cuyo `inicio` está en el futuro | Se acepta y queda `ATENDIDA` (lectura) | Se rechaza si `cita.inicio > ahora_utc()` (estrictamente futuro). Con `inicio <= ahora` se permite. Sin tolerancia. No se crea la nota ni cambia la cita. Código por fijar (recomendado 422) | **Confirmado (R1).** El comportamiento actual la contradice | No se cierra una cita que aún no ocurrió |
| CN-05 | Medio | CONSULTA sobre una cita `CANCELADA` o `NO_ASISTIO` | ✔ Da 409 `TRANSICION_INVALIDA`: se rechaza con un código que habla de citas, no de notas | Decidir si se rechaza. Si sí, usar un código propio | Pendiente | Una atención real podría no poder documentarse |
| CN-06a | Medio | ENFERMERIA (u otro rol distinto de MEDICO) registra una ADENDA | ✔ Se permite a ENFERMERIA (lectura de `_exigir_rol_para_tipo`) | Solo el MEDICO registra adendas. ENFERMERIA y los demás roles reciben 403 `PROHIBIDO`. Detalle abierto: si basta cualquier médico o solo el autor de la nota original | **Confirmado (R2).** El comportamiento actual y ARQUITECTURA §3 la contradicen | Corregir o complementar un registro legal es responsabilidad médica |
| CN-06b | Medio | MEDICO escribe una nota ENFERMERIA | Se permite (lectura) | Definir si el médico puede escribir notas de enfermería | Pendiente. §3 solo dice que solo MEDICO hace CONSULTA | Quién escribe qué define la responsabilidad profesional |
| CN-07 | Medio | Llamada directa con `NotaCrear.model_construct` | Las reglas por tipo viven solo en el schema. ✔ Una CONSULTA con `nota_corregida_id` llegó hasta la FK | Que el service también las valide | Confirmado (`schemas.py` define las reglas) | Un llamador interno podría guardar combinaciones inválidas e inmutables |
| CN-08 | Medio | Rol sin permiso para el tipo de nota (403 `PROHIBIDO`) | El service lanza el error sin llamar a auditoría. Los fallos 404, 409 y 422 tampoco se registran. En la auditoría de la sesión de prueba solo hay `OK` | Registrar `DENEGADO` (y `FALLIDO` si se decide) | DENEGADO confirmado (§4 promete auditar los 403). FALLIDO pendiente | Los intentos de escribir en una historia sin permiso no dejan rastro |
| CN-09 | Medio | `anular_alergia` sin chequeo de rol ni de estado del paciente | ✔ El service lo permitió con rol ADMISION. Por HTTP lo frena `HISTORIA_ESCRIBIR`. Con paciente inactivo no hay chequeo, a diferencia de `registrar_alergia` | Decidir quién anula y si aplica a pacientes inactivos (como la adenda) | Permiso por HTTP confirmado. Resto pendiente | Define quién puede retirar de hecho una alerta de seguridad |
| CN-10 | **Alto** | `listar_alergias(incluir_anuladas=True)` | Devuelve el registro de anulación como una fila más, con la misma sustancia y `anulada=False`, junto con las anuladas | `listar_alergias` no devuelve alergias anuladas ni los registros de anulación, solo las activas. Detalle abierto: qué hacer con el parámetro `incluir_anuladas` (recomendado quitarlo). Consecuencia aceptada: la API deja de ofrecer el historial de anuladas (siguen en la base y en la auditoría) | **Confirmado (R2)** para el listado. El comportamiento actual la contradice | Un cliente no debe mostrar como activa una alergia ya anulada |
| CN-10b | Medio | Respuesta de `anular_alergia` | Responde con el registro de anulación (id nuevo, `anulada=False`), no con el original | Definir qué devuelve `anular` | Pendiente. La decisión de R2 trata del listado | El cliente puede confundir el registro de anulación con una alergia |
| CN-11 | **Alto** | Anular por error una alergia real | Desaparece de `alergias_activas` y de la alerta de prescripción. No hay forma de revertir; solo registrar una nueva (lectura) | Anular exige una confirmación explícita adicional. Sin ella, la alergia sigue en `alergias_activas` y en la alerta de prescripción. Detalles abiertos: misma persona o un segundo usuario, dos llamadas o un campo de confirmación, caducidad de la solicitud pendiente (dos llamadas implican una tabla nueva) | **Confirmado (principio) (R2).** Los detalles siguen pendientes | Un error humano no debe borrar una alerta de seguridad del paciente |
| CN-12 | Bajo | Dos anulaciones simultáneas | El `UNIQUE(anula_a_id)` falla y lo atrapa el handler global como `CONFLICTO`, no como `ALERGIA_YA_ANULADA` (lectura) | Mapear a `ALERGIA_YA_ANULADA` | Confirmado (ese código ya existe) | Bajo; es un mensaje de error impreciso |
| CN-13 | **Alto** | Diagnóstico equivocado en una CONSULTA | Una ADENDA no admite diagnósticos, así que el error sigue en `resumen` y no se puede retractar | Debe existir un mecanismo para corregir o retractar un diagnóstico sin modificar la nota original. Invariantes: la nota y su hash no cambian y `verificar_integridad` sigue dando íntegro; el diagnóstico retractado deja de figurar entre los recientes (o figura como corregido); la corrección queda con autor, fecha y auditoría. Detalles abiertos: forma del mecanismo, quién puede corregir, si se exige motivo, si se puede indicar un reemplazo | **Confirmado (necesidad) (R2).** El diseño sigue pendiente | Un diagnóstico erróneo no debe seguir en el resumen que lee el siguiente profesional |
| CN-14 | Bajo | `resumen` con adendas, ENFERMERIA o diagnósticos presuntivos | "Recientes" = diagnósticos de las 3 últimas CONSULTA por secuencia, sin fecha ni filtro de tipo de diagnóstico | El resumen toma los diagnósticos de las **5 últimas consultas**, ordenadas por secuencia. Detalles abiertos: si "cinco" se refiere a consultas (lectura adoptada) o a diagnósticos, y si cuentan los diagnósticos presuntivos | **Confirmado (R2)** con la unidad por confirmar | El clínico ve una ventana mayor del historial reciente |
| CN-15 | **Alto** | `verificar_integridad` sobre una historia alterada | ✔ El evento queda con `resultado="OK"`, y solo `detalle` dice `integro:false` | Con una inconsistencia, el evento de auditoría guarda un `resultado` distinto de `OK` (recomendado `FALLIDO`; el valor exacto por confirmar). Con una historia íntegra sigue `OK`. El contrato recomendado también pedía una alerta, cuyo canal no está definido | **Confirmado (R2)** para el `resultado`. La alerta y el valor exacto siguen pendientes | Una manipulación del registro legal no debe quedar en la bitácora como una operación normal |
| CN-16 | Medio | Alterar o borrar alergias con acceso a la BD | La cadena de hash cubre solo las notas. Las alergias dependen solo de los triggers (lectura) | La verificación de integridad detecta la alteración o el borrado de alergias. Detalles abiertos: cadena propia o incluirlas en la verificación actual, y dónde se reporta. Consecuencias: borrar la última alergia tiene el mismo problema que FR-06; hacen falta hashes guardados (sin migraciones, ARQUITECTURA §7) y las alergias existentes no los tienen | **Confirmado (objetivo) (R2).** El mecanismo sigue pendiente | Las alergias, críticas para la seguridad, no pueden ser alterables sin detección |
| CN-17 | Medio | Reescribir la cadena completa con acceso total al archivo | No se detecta, porque el hash no usa secreto | Anclaje externo periódico | Confirmado como limitación conocida (§7) | El registro no puede considerarse a prueba de manipulación total |
| CN-18 | Bajo | Adenda que apunta a una nota inexistente o de otro paciente, o `creada_en` que retrocede respecto de la secuencia | La verificación solo mira secuencia, enlace de hash y contenido, no la semántica (lectura) | `verificar_integridad` reporta inconsistencia si una ADENDA tiene `nota_corregida_id` inexistente o de otro paciente (recomendado incluir también que apunte a otra adenda, por coherencia con la creación). También si `creada_en` es menor que el de la nota anterior: la monotonía es **no decreciente**, con igualdad permitida, porque FR-08 hace que varias notas compartan el segundo. Con dos inconsistencias en la misma nota, el orden de reporte no está definido | **Confirmado (R2)** | Una corrección no debe quedar apuntando a la nota equivocada, ni la línea de tiempo de la historia invertirse sin que se note |
| CN-19 | Medio | Cualquier médico o enfermera lee cualquier historia | Permitido y auditado | Control de paciente asignado y acceso de emergencia | Confirmado como limitación (§7) | Riesgo de acceso indebido a datos sensibles |

## Decisiones

Las decisiones las tomó una persona. Cada ronda pidió cerrar solo los modos listados.

**R1 (2026-12-15)**
- FR-02: `desde` no puede ser mayor que `hasta`.
- FR-04: se permite una nota con `creada_en` igual a `desde` o `hasta`.
- FR-05: paginar las consultas cuando las notas pasen de 50. Se aplica al listado (FR-05a). La verificación de integridad (FR-05b) no quedó cubierta.
- CN-02: rechazar `cita_id` en ENFERMERIA.
- CN-03: los médicos solo registran consultas de sus propias citas.
- CN-04: no se puede registrar una consulta sobre una cita cuyo inicio está en el futuro.

**R2 (2026-12-16)**
- FR-08: no guardar microsegundos.
- FR-09: no permitir signos vitales incoherentes. Una línea idéntica llegó etiquetada "EQ-09", que no existe en este documento. Se trató como FR-09 y no se creó un ID nuevo.
- FR-10: pedir reintento ante `database is locked`.
- EQ-01: normalizar según el contrato recomendado.
- EQ-03: aceptar el contrato recomendado (U00–U85).
- EQ-05: rechazar duplicados.
- EQ-06: el mismo diagnóstico en las últimas consultas es válido y no se deduplica.
- EQ-07: aceptar el contrato recomendado (clave de idempotencia).
- NV-04: normalizar a `None`.
- NV-05: no permitir consultas sin cita.
- CN-02: reafirmado (ya cerrado en R1).
- CN-06: solo el médico registra adendas (CN-06a).
- CN-10: no mostrar las alergias anuladas.
- CN-11: solicitar doble confirmación.
- CN-13: generar un mecanismo de corrección.
- CN-14: mostrar las cinco más recientes.
- CN-15, CN-16 y CN-18: aceptar el contrato recomendado.

## Pendientes que siguen abiertos

**Detalles sin decidir dentro de modos ya confirmados**
- FR-02, CN-03, CN-04, FR-10: status y código de error.
- FR-05a: `limit > 50` se rechaza o se recorta.
- EQ-01: rechazar o fusionar duplicados.
- EQ-03: comportamiento de U86–U99.
- EQ-05: mismo código con distinto `tipo` o descripción.
- EQ-07: nombre y lugar de la clave, alcance, vigencia, obligatoriedad, misma clave con distinto contenido, almacenamiento.
- CN-06a: cualquier médico o solo el autor.
- CN-10: qué hacer con `incluir_anuladas`.
- CN-11: quién confirma, mecanismo, caducidad.
- CN-13: forma del mecanismo, quién corrige, motivo, reemplazo.
- CN-14: unidad de "cinco" y diagnósticos presuntivos.
- CN-15: canal de la alerta y valor exacto de `resultado`.
- CN-16: cadena propia o extender la verificación; dónde se reporta; alergias ya guardadas.
- CN-18: si incluir "apunta a otra adenda".

**Modos que siguen pendientes**
- FR-05b, FR-06, FR-07, FR-09b, CN-05, CN-06b, CN-08 (FALLIDO), CN-09, CN-10b, NV-02 (si se guarda recortado).

**Documentación**
- `ARQUITECTURA.md` ya refleja las decisiones de R1 y R2, marcadas como *(decidido)*, y las reúne en su sección 8. Cuando una decisión se implemente, hay que quitarle esa marca.

## Prioridades sugeridas

1. **NV-01 y NV-02:** el registro es inmutable, así que un dato vacío queda para siempre. NV-01 además puede afectar la alerta de alergias.
2. **CN-10, CN-10b y CN-11:** son de seguridad del paciente. CN-10 y CN-11 ya tienen decisión; falta fijar el mecanismo de CN-11 y qué devuelve `anular`.
3. **CN-15, FR-06 y FR-07:** la verificación de integridad hoy pasa por alto manipulaciones y las reporta como normales. CN-15 ya tiene contrato.
4. **CN-01:** hoy da un diagnóstico falso, y la corrección es pequeña.
5. **CN-13 y EQ-07:** ya hay decisión de principio; falta diseñar la corrección de diagnósticos y la clave de idempotencia.

## Nota sobre los tests existentes

Cuando se escriban o ajusten los tests, estos de `tests/test_historia_clinica_service.py` y `tests/conftest.py` chocan con las decisiones:

- Casi todos los que crean una CONSULTA sin `cita_id` (NV-05). Cada consulta necesita su propia cita, pasada (CN-04) y del médico que escribe (CN-03), porque cada una queda `ATENDIDA`.
- La fixture `crear_cita` crea citas a +1 día. Con CN-04 debe crearlas pasadas.
- `test_nota_de_enfermeria_con_cita_no_cambia_la_cita` (CN-02).
- `test_enfermeria_puede_hacer_adenda` (CN-06a).
- `test_listar_incluyendo_anuladas_las_marca` (CN-10).
- `test_diagnosticos_solo_de_las_3_ultimas_consultas` (CN-14).
- `test_detecta_contenido_alterado` pasa sin comprobar FR-07.

Los casos con detalles abiertos solo se pueden fijar por sus invariantes. Los pendientes deberían escribirse como tests esperados (`xfail` o `skip`), no como especificación.

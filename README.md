# API de Historias Clínicas

> **Proyecto didáctico.** Este repositorio es un ejercicio del curso de Platzi
> [**Curso de testing y code review con AI**](https://platzi.com/cursos/ai-testing-code-review).
> Es un MVP construido con asistencia de IA para practicar, sobre código real,
> la escritura de tests y la revisión de código (code review). **No es un
> sistema listo para producción ni debe usarse con datos reales de pacientes.**

## ¿De qué trata?

Una API REST para gestionar historias clínicas, organizada por dominios:

| Dominio | Qué hace |
|---|---|
| `usuarios` | Login (JWT), usuarios, roles y permisos (RBAC) |
| `pacientes` | Datos demográficos |
| `citas` | Agenda de citas con control de solapes |
| `historia_clinica` | Notas, diagnósticos y alergias — **inmutables** |
| `prescripcion` | Recetas con alerta de alergias — **inmutables** |
| `auditoria` | Bitácora de accesos y cambios |

Tecnologías: Python 3.12, FastAPI, SQLAlchemy, SQLite y Docker. Solo backend, sin frontend.

La historia clínica es un registro legal: no se edita ni se borra. Las correcciones se hacen
con adendas y anulaciones, y cada nota queda encadenada con un hash para detectar alteraciones.

## Por qué sirve para el curso

El proyecto trae reglas de negocio e invariantes de seguridad que conviene probar y revisar:

- Inmutabilidad (API, triggers de base de datos y cadena de hashes).
- Permisos por rol y separación de funciones.
- Máquina de estados de las citas y validación de solapes.
- Alerta de alergias al prescribir.
- Auditoría transaccional.

**Por diseño, el proyecto no incluye tests.** Escribirlos es parte del ejercicio, igual que revisar
el código y las limitaciones conocidas (sección 7 de [ARQUITECTURA.md](ARQUITECTURA.md)).

## Requisitos

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) con Docker Compose.
- Opcional, para correr sin Docker: Python 3.12 o superior.

## Cómo levantarlo con Docker

1. Crea el archivo de entorno a partir del ejemplo:

   ```powershell
   Copy-Item .env.example .env
   ```

2. Edita `.env` y cambia, como mínimo:

   - `JWT_SECRET`: secreto de firma, de al menos 32 caracteres. Para generar uno:

     ```powershell
     python -c "import secrets; print(secrets.token_urlsafe(48))"
     ```

   - `ADMIN_PASSWORD`: clave del administrador inicial (10 a 72 caracteres).

3. Construye y arranca:

   ```powershell
   docker compose up -d --build
   ```

4. Comprueba que responde:

   ```powershell
   curl http://localhost:8000/health
   ```

   Debe devolver `{"estado":"ok"}`.

La documentación interactiva (Swagger) queda en http://localhost:8000/docs.

Al primer arranque se crea el usuario `ADMIN` con `ADMIN_USERNAME` y `ADMIN_PASSWORD` de tu `.env`.
Los datos se guardan en el volumen `db_data`, así que sobreviven a reiniciar o recrear el contenedor.

Comandos útiles:

```powershell
docker compose logs -f api
```

```powershell
docker compose down
```

```powershell
docker compose down -v
```

El último comando también borra el volumen, es decir, **toda la base de datos**.

## Cómo levantarlo sin Docker (opcional)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Define las variables de entorno (o déjalas en `.env`) y arranca con un solo worker, porque SQLite admite un único escritor:

```powershell
uvicorn app.main:app --port 8000
```

Sin `DATABASE_URL`, la base se crea en `./data/medical_history.db`.

## Primer recorrido

1. Entra con el administrador (usa la clave de tu `.env`) y copia el `access_token`:

   ```powershell
   curl -X POST http://localhost:8000/auth/login -d "username=admin" -d "password=<ADMIN_PASSWORD>"
   ```

2. En Swagger (`/docs`) pulsa **Authorize** y pega las credenciales.
3. Crea un usuario `MEDICO` (exige `registro_profesional`) y uno `ADMISION` con `POST /usuarios`.
4. Con `ADMISION`, registra un paciente y agenda una cita.
5. Con `MEDICO`, registra una nota `CONSULTA` ligada a la cita, una alergia y una receta.
6. Con `ADMIN`, consulta `GET /auditoria/eventos` para ver quién accedió a qué.

El administrador no ve datos clínicos: por eso hacen falta los otros roles.

## Documentación

- [ARQUITECTURA.md](ARQUITECTURA.md): estructura, dominios, inmutabilidad, seguridad y limitaciones.
- [ENDPOINTS.md](ENDPOINTS.md): todos los endpoints, permisos, cuerpos y errores.

## Estructura

```
app/
├── main.py
├── core/        # configuración, base de datos, seguridad, errores
└── domains/     # usuarios, pacientes, citas, historia_clinica, prescripcion, auditoria
```

## Curso

[Curso de testing y code review con AI — Platzi](https://platzi.com/cursos/ai-testing-code-review)

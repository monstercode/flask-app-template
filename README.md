# Flask App Template

Plantilla de API Flask con inyección de dependencias por YAML (`ServiceProvider`),
logging con contexto (`master_logger`), PostgreSQL (psycopg 3 + pool), Redis,
migraciones con yoyo y despliegue con gunicorn + Docker.

## Estructura

```
app/
├── app_flask.py            # Fábrica Flask, blueprints, CSRF, manejo de errores
├── app_services.py         # ServiceProvider (inyección de dependencias por YAML)
├── app_logger.py           # Logger único (master_logger + handler/formato)
├── entrypoint.py           # Migra y hace exec de gunicorn o de un comando (APP_PROCESS)
├── commands/               # Comandos CLI (crear usuario, ...)
├── migrations/             # Migraciones SQL de yoyo (no modificar las ya aplicadas)
├── libs/
│   ├── master_logger.py
│   ├── service_provider.py
│   └── auth.py             # bcrypt, sesión, CSRF, @login_required
├── routes/                 # HTTP: validación de entrada y delegación a casos de uso
│   └── api_models/         # Parseo/validación de peticiones
└── services/
    ├── definitions/        # storage.yaml, integrations.yaml, use_cases.yaml
    ├── integrations/       # Clientes de servicios externos (APIs de terceros)
    ├── repositories/       # Acceso a la base de datos (solo SQL)
    ├── storage/            # db_postgresql.py, redis.py
    └── use_cases/          # Lógica de negocio
```

Flujo de una petición: `route` → `api_models` (forma/tipos) → `services.get("use_cases.x")`
(reglas de negocio) → `repositories` / `integrations` → `storage`.

Los errores de `services/use_cases/errors.py` se traducen a HTTP en `app_flask.py`
(400, 401, 403, 404, 409, 429).

## Inyección de dependencias

Los servicios se declaran en `services/definitions/*.yaml`:

```yaml
use_cases.auth:
  class: services.use_cases.auth_use_case.AuthUseCase
  named_arguments:
    users_repository: "@repositories.users"   # otro servicio
    cache: "@storage.redis"
    max_login_attempts: 5                     # literal
  is_singleton: true
```

Para loguear, importá siempre `from app_logger import logger` (no se inyecta).

Usá siempre `named_arguments` (nunca `arguments` posicionales): no dependen del orden
de los parámetros del `__init__`.

`$VAR` = variable de entorno, `@servicio` = otro servicio, `^modulo.objeto` = objeto
importado; cualquier otro valor es literal. Los servicios se crean de forma perezosa,
así que cada worker de gunicorn abre sus propias conexiones después del fork.

Para añadir una entidad: migración → repositorio → caso de uso → `api_models` →
blueprint (registrado en `app_flask.py`) → definiciones en los YAML.

## Levantar con Docker

```bash
cp .env.example .env    # completar SECRET_KEY y POSTGRES_PASSWORD
docker compose up -d --build
docker compose run --rm -e APP_PROCESS=create_user app admin
```

El contenedor arranca con `app/entrypoint.py`, que:

1. Aplica las migraciones pendientes (con lock de yoyo: seguro con varias réplicas).
2. Reemplaza su proceso con `os.execv` según `APP_PROCESS`:
   - `web` (por defecto): gunicorn con la app Flask.
   - `<nombre>`: `python commands/<nombre>.py`, con los argumentos que reciba el contenedor.

Gracias al exec, gunicorn (o el comando) queda como PID 1 y recibe `SIGTERM` directamente.

La app se sirve con **gunicorn** (workers `gthread`, configurado en `gunicorn.conf.py`),
nunca con el servidor de desarrollo de Flask.

Para probar en local por HTTP pon `SESSION_COOKIE_SECURE=0`; en producción déjalo en
`1` detrás de un proxy con TLS y ajusta `TRUSTED_PROXY_COUNT` / `FORWARDED_ALLOW_IPS`.

## Endpoints de ejemplo

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/health` | Liveness (no toca dependencias) |
| GET | `/ping` | Responde `{"message": "pong"}` |
| GET | `/api/auth/me` | Usuario actual + token CSRF |
| POST | `/api/auth/login` | Login (bloqueo tras 5 intentos fallidos / 15 min) |
| POST | `/api/auth/logout` | Logout |

Toda petición `POST/PUT/PATCH/DELETE` a `/api/` necesita el header `X-CSRF-Token`
(se obtiene en `GET /api/auth/me` y se renueva en login/logout).

## Desarrollo sin Docker

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
set -a; . ./.env; set +a
python app/entrypoint.py                                 # migra y levanta gunicorn
APP_PROCESS=create_user python app/entrypoint.py admin   # migra y crea un usuario
```

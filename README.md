# Flask App Template

Plantilla de API Flask con inyección de dependencias por YAML (`ServiceProvider`),
logging con contexto (`master_logger`), PostgreSQL (psycopg 3 + pool), Redis,
migraciones con yoyo y despliegue con gunicorn + Docker.

## Estructura

```
entrypoint.py               # Migra y hace exec de gunicorn o de un comando (APP_PROCESS)
gunicorn.conf.py            # Configuración de gunicorn
tests/                      # pytest; conftest.py levanta PostgreSQL con testcontainers
app/
├── app_flask.py            # Fábrica Flask, blueprints, CSRF, manejo de errores
├── app_services.py         # ServiceProvider (inyección de dependencias por YAML)
├── app_logger.py           # Logger único (master_logger + handler/formato)
├── commands/               # Scripts CLI, se lanzan con APP_PROCESS=<nombre>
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

Los servicios se declaran en `services/definitions/*.yaml` (este es el del ejemplo de auth):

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
cp .env.example .env    # completar SECRET_KEY, POSTGRES_PASSWORD y REDIS_PASSWORD
docker compose up -d --build
docker compose run --rm -e APP_PROCESS=<comando> app [args]   # scripts de commands/
```

El contenedor arranca con `entrypoint.py` (en la raíz del repo), que:

1. Aplica las migraciones pendientes (ver «Migraciones y lock» más abajo).
2. Reemplaza su proceso con `os.execv` según `APP_PROCESS`:
   - `web` (por defecto): gunicorn con la app Flask.
   - `<nombre>`: `python commands/<nombre>.py`, con los argumentos que reciba el contenedor.

Gracias al exec, gunicorn (o el comando) queda como PID 1 y recibe `SIGTERM` directamente.

### Migraciones y lock

Las migraciones corren en cada arranque, así código y esquema se despliegan juntos.
Para que varios pods arrancando a la vez no migren en paralelo, `entrypoint.py` toma un
**advisory lock de PostgreSQL** antes de llamar a yoyo:

- El lock pertenece a la conexión: si el pod muere (SIGKILL, OOM, nodo caído), PostgreSQL
  lo libera solo. No hay TTL que adivinar.
- Con ese lock tomado nadie más puede estar migrando, así que una fila huérfana en
  `yoyo_lock` (de un pod muerto) se borra en vez de bloquear los arranques siguientes.
- Las conexiones de migración activan keepalives TCP y `client_connection_check_interval`
  del lado del servidor: si el pod muere a mitad de una sentencia larga, PostgreSQL la aborta
  en segundos en vez de retener los locks de la tabla hasta que termine.

La explicación completa está en los comentarios de `entrypoint.py`. A tener en cuenta:

- **Migrá solo a través de `entrypoint.py`.** Un `yoyo apply` manual saltea el advisory lock.
- **Migraciones compatibles hacia atrás.** Durante un rolling update los pods viejos siguen
  sirviendo con el esquema nuevo: primero agregar, migrar código, y recién después borrar.
- **`MIGRATIONS_LOCK_TIMEOUT_SECONDS`** (120 s) es lo que un pod espera a que otro termine.
  Si una migración puede tardar más, subilo junto con el `startupProbe` de Kubernetes.

La app se sirve con **gunicorn** (workers `gthread`, configurado en `gunicorn.conf.py`),
nunca con el servidor de desarrollo de Flask.

### Redis: autenticación y prefijo

`services/storage/redis.py` (`storage.redis`) acepta, además de `REDIS_URL`:

- `REDIS_PASSWORD`: contraseña (`requirepass`). En `docker-compose.yml` es obligatoria.
- `REDIS_USERNAME`: usuario ACL (Redis 6+), habitual en servicios gestionados. Vacío = `default`.
- `REDIS_KEY_PREFIX`: prefijo para las claves en `get`, `set`, `delete` e `increment` (p.ej. `app:`).
  Útil para compartir un Redis o limitar un usuario ACL a `~app:*`. `client` (cliente crudo) no lo aplica.

Usuario y contraseña van separados de la URL para no tener que escapar caracteres especiales.

Para probar en local por HTTP pon `SESSION_COOKIE_SECURE=0`; en producción déjalo en
`1` detrás de un proxy con TLS y ajusta `TRUSTED_PROXY_COUNT` / `FORWARDED_ALLOW_IPS`.

## Endpoints

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/health` | Liveness (no toca dependencias) |
| GET | `/ping` | Responde `{"message": "pong"}` |
| GET | `/api/csrf-token` | Token CSRF de la sesión |

Toda petición `POST/PUT/PATCH/DELETE` a `/api/` necesita el header `X-CSRF-Token`
con el token de `GET /api/csrf-token` (y la cookie de sesión).

## Ejemplo incluido: autenticación (desactivado)

El template arranca limpio, sin tablas ni rutas de negocio. Como referencia trae un
ejemplo completo de autenticación **desactivado**: cada pieza está comentada (o, las
migraciones, renombradas a `.sql.example`) con un encabezado `EJEMPLO (desactivado)`.

| Pieza | Archivo |
|---|---|
| Migración (tabla `users`) | `migrations/0001_example_users.sql.example` (+ `.rollback.sql.example`) |
| Repositorio | `services/repositories/users_repository.py` |
| Caso de uso (login con bloqueo en Redis, alta) | `services/use_cases/auth_use_case.py` |
| Definiciones | `repositories.users` en `storage.yaml`, `use_cases.auth` en `use_cases.yaml` |
| Modelo de petición | `routes/api_models/auth.py` |
| Rutas `/api/auth/login`, `/logout`, `/me` | `routes/auth.py` + import y `register_blueprint` en `app_flask.py` |
| Comando para crear usuarios | `commands/create_user.py` |

Las migraciones no están comentadas sino renombradas: un `.sql` con todo comentado
se aplicaría vacío y yoyo lo daría por aplicado para siempre.

**Para activarlo:** quitá la extensión `.example` a las dos migraciones y descomentá
el resto de piezas de la tabla. Después:

```bash
docker compose up -d --build
docker compose run --rm -e APP_PROCESS=create_user app admin
```

**Si no lo necesitás:** borrá esos archivos y los bloques comentados de los YAML y de
`app_flask.py`.

## Desarrollo sin Docker

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
set -a; . ./.env; set +a
python entrypoint.py                              # migra y levanta gunicorn
APP_PROCESS=<comando> python entrypoint.py [args]  # migra y corre app/commands/<comando>.py
```

## Tests

Requieren Docker: `tests/conftest.py` levanta PostgreSQL (`postgres:17-alpine`) y Redis
con contraseña (`redis:7-alpine`), las mismas imágenes que `docker-compose.yml`, con
[testcontainers](https://testcontainers.com/) una vez por sesión y los borra al terminar.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

Qué cubren:

- `test_migrations.py`: aplica todas las migraciones de `app/migrations` (y las de ejemplo)
  sobre una base vacía. Si una migración tiene un error, falla en CI y no al arrancar
  los pods en producción (`entrypoint.py` migra al arrancar). También prueba el lock:
  espera y timeout, fila huérfana de `yoyo_lock`, y un proceso matado con SIGKILL a mitad
  de una migración (el siguiente arranque tiene que migrar en segundos).
- `test_services.py`: instancia cada servicio de los YAML (`get_all_services_names()`),
  con mocks para lo que conecta en `__init__`. Atrapa errores de tipeo en `class:` o
  argumentos que no coinciden, que el `ServiceProvider` solo detecta en el primer `get()`.
  Si agregás un servicio que conecta al construirse, sumá su patch en `NETWORK_PATCHES`.
- `test_postgresql.py`, `test_redis.py`: los clientes de storage contra contenedores reales.

Fixtures disponibles:

- `postgres_container`: el contenedor de PostgreSQL.
- `postgres_env`: define `POSTGRES_HOST/PORT/USER/PASSWORD/DB` apuntando al contenedor.
- `db`: `services.get("storage.postgresql")`, resuelto por el `ServiceProvider` como en la app.
- `empty_database`: base nueva y vacía en el contenedor (`POSTGRES_DB` apunta a ella durante el test).
- `redis_container`, `redis_env` (`REDIS_URL`, `REDIS_PASSWORD`), `redis_admin` (cliente crudo).
- `cache`: `services.get("storage.redis")`, con la base de Redis vaciada antes y después de cada test.

`pytest.ini` añade la raíz y `app/` al `sys.path`, así los tests importan igual que el código
(`from services... import ...`, `from app_services import services`).

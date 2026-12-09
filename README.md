# Flask App Template

Plantilla de API Flask con inyección de dependencias por YAML (`ServiceProvider`),
logging con contexto (`master_logger`), PostgreSQL (psycopg 3 + pool), Redis,
migraciones con yoyo y despliegue con gunicorn + Docker.

## Estructura

```
entrypoint.py           # Migra y hace exec de gunicorn o de un job (APP_PROCESS)
gunicorn.conf.py        # Configuración de gunicorn
migrations/
├── runner.py           # Aplica las migraciones con lock (python -m migrations.runner)
└── sql/                # Migraciones de yoyo: AAAA_MM_DD_nombre.sql (no modificar las ya aplicadas)
core/                   # Lógica de negocio: no sabe que existe Flask
├── container.py        # from core.container import services  (ServiceProvider)
├── logger.py           # from core.logger import logger
├── definitions/        # storage.yaml, integrations.yaml, use_cases.yaml
├── libs/               # master_logger, service_provider
├── integrations/       # Clientes de servicios externos
├── repositories/       # Acceso a la base de datos (solo SQL)
├── storage/            # db_postgresql.py, redis.py
└── use_cases/          # Reglas de negocio y errors.py
web/                    # Todo lo HTTP
├── server.py           # Fábrica Flask (web.server:flask_app), request id, manejo de errores
└── routes/             # Blueprints: validación de entrada y delegación a casos de uso
    └── api_models/     # Parseo/validación de peticiones
jobs/                   # Procesos del cluster (CronJobs): APP_PROCESS=jobs.<nombre>
commands/               # Scripts manuales: python -m commands.<nombre>
tests/                  # pytest + testcontainers
```

### Imports y regla de dependencias

La raíz del repo es la raíz de los imports: todo se importa como `core.…`, `web.…`, y se
ejecuta desde la raíz con `python -m` (o gunicorn). Python agrega el directorio actual al
`sys.path`, así que no hay ningún `sys.path.insert` en el código.

`web`, `jobs` y `commands` importan de `core`; `core` nunca importa de ellos (ni de Flask).
`tests/test_entrypoint.py` lo verifica.

| Proceso | Cómo se lanza | ¿Migra? |
|---|---|---|
| Web | `APP_PROCESS=web` (por defecto) → `gunicorn web.server:flask_app` | Sí |
| Job / CronJob | `APP_PROCESS=jobs.<nombre>` → `python -m jobs.<nombre>` | Sí |
| Command | `python -m commands.<nombre>` (sin entrypoint) | No |

Flujo de una petición: `web/routes` → `api_models` (forma/tipos) → `services.get("use_cases.x")`
(reglas de negocio) → `repositories` / `integrations` → `storage`.

Los errores de `core/use_cases/errors.py` se traducen a HTTP en `web/server.py`
(400, 401, 403, 404, 409, 429).

## Inyección de dependencias

Los servicios se declaran en `core/definitions/*.yaml`. Por ejemplo:

```yaml
use_cases.items:
  class: core.use_cases.items_use_case.ItemsUseCase
  named_arguments:
    items_repository: "@repositories.items"   # otro servicio
    cache: "@storage.redis"
    page_size: 50                             # literal
  is_singleton: true
```

Para loguear, importá siempre `from core.logger import logger` (no se inyecta).

Usá siempre `named_arguments` (nunca `arguments` posicionales): no dependen del orden
de los parámetros del `__init__`.

`$VAR` = variable de entorno, `@servicio` = otro servicio, `^modulo.objeto` = objeto
importado; cualquier otro valor es literal. Los servicios se crean de forma perezosa,
así que cada worker de gunicorn abre sus propias conexiones después del fork.

Para añadir una entidad: migración → repositorio → caso de uso → `api_models` →
blueprint (registrado en `web/server.py`) → definiciones en los YAML.

## Levantar con Docker

```bash
cp .env.example .env    # completar POSTGRES_PASSWORD y REDIS_PASSWORD
docker compose up -d --build
docker compose run --rm -e APP_PROCESS=jobs.<nombre> app [args]            # un job (migra)
docker compose run --rm --entrypoint python app -m commands.<nombre> [args]  # un command (no migra)
```

El contenedor arranca con `entrypoint.py` (en la raíz del repo), que:

1. Aplica las migraciones pendientes con `migrations/runner.py` (ver «Migraciones y lock» más abajo).
2. Reemplaza su proceso con `os.execv` según `APP_PROCESS`:
   - `web` (por defecto): gunicorn con la app Flask.
   - `jobs.<nombre>`: `python -m jobs.<nombre>`, con los argumentos que reciba el contenedor.
     Un CronJob de Kubernetes usa la misma imagen con `APP_PROCESS=jobs.<nombre>`; el lock de
     migraciones cubre el caso de que coincida con un deploy.

Gracias al exec, gunicorn (o el job) queda como PID 1 y recibe `SIGTERM` directamente.

### Migraciones y lock

Las migraciones corren en cada arranque, así código y esquema se despliegan juntos.
Para que varios pods arrancando a la vez no migren en paralelo, `migrations/runner.py` toma un
**advisory lock de PostgreSQL** antes de llamar a yoyo:

- El lock pertenece a la conexión: si el pod muere (SIGKILL, OOM, nodo caído), PostgreSQL
  lo libera solo. No hay TTL que adivinar.
- Con ese lock tomado nadie más puede estar migrando, así que una fila huérfana en
  `yoyo_lock` (de un pod muerto) se borra en vez de bloquear los arranques siguientes.
- Las conexiones de migración activan keepalives TCP y `client_connection_check_interval`
  del lado del servidor: si el pod muere a mitad de una sentencia larga, PostgreSQL la aborta
  en segundos en vez de retener los locks de la tabla hasta que termine.

La explicación completa está en los comentarios de `migrations/runner.py`. A tener en cuenta:

- **Migrá solo a través del runner** (`entrypoint.py` o `python -m migrations.runner`).
  Un `yoyo apply` manual saltea el advisory lock.
- **Nombre: `migrations/sql/AAAA_MM_DD_nombre_de_migracion.sql`**, p.ej.
  `2026_12_15_create_items.sql` (rollback opcional: `2026_12_15_create_items.rollback.sql`).
  yoyo las aplica en orden alfabético, que con la fecha como prefijo es el orden cronológico.
- **Las migraciones van en `migrations/sql/`**, no junto a `runner.py`: yoyo toma como
  migración cualquier `.py` o `.sql` de la carpeta que lee, y ejecutaría el runner.
- **Migraciones compatibles hacia atrás.** Durante un rolling update los pods viejos siguen
  sirviendo con el esquema nuevo: primero agregar, migrar código, y recién después borrar.
- **`MIGRATIONS_LOCK_TIMEOUT_SECONDS`** (120 s) es lo que un pod espera a que otro termine.
  Si una migración puede tardar más, subilo junto con el `startupProbe` de Kubernetes.

La app se sirve con **gunicorn** (workers `gthread`, configurado en `gunicorn.conf.py`),
nunca con el servidor de desarrollo de Flask.

### Redis: autenticación y prefijo

`core/storage/db_redis.py` (`storage.redis`) acepta, además de `REDIS_URL`:

- `REDIS_PASSWORD`: contraseña (`requirepass`). En `docker-compose.yml` es obligatoria.
- `REDIS_USERNAME`: usuario ACL (Redis 6+), habitual en servicios gestionados. Vacío = `default`.
- `REDIS_KEY_PREFIX`: prefijo para las claves en `get`, `set`, `delete` e `increment`, separado
  por `:` (p.ej. `app` → `app:foo`). Vacío = las claves quedan tal cual.
  Útil para compartir un Redis o limitar un usuario ACL a `~app:*`. `client` (cliente crudo) no lo aplica.

Usuario y contraseña van separados de la URL para no tener que escapar caracteres especiales.

Detrás de un reverse proxy o load balancer, ajustá `TRUSTED_PROXY_COUNT` / `FORWARDED_ALLOW_IPS`.

## Endpoints

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/health` | Liveness (no toca dependencias) |
| GET | `/ping` | Responde `{"message": "pong"}` |

## Qué no trae (a propósito)

El template no tiene lógica de dominio: ni tablas, ni migraciones, ni casos de uso, ni
autenticación. Arranca con PostgreSQL, Redis, migraciones, logging y DI listos para usar.

- **Auth:** depende del servicio (JWT/JWKS, `X-API-Key`, sesión con cookies para un
  frontend...). Va en `web/` como un `before_request` o un decorador; si necesita estado
  (claves, usuarios), su lógica va en `core/`.
- **Sesión y CSRF:** la app no usa cookies ni `SECRET_KEY`. Si agregás sesión de Flask,
  definí `SECRET_KEY` en `web/server.py` y protegé las rutas con CSRF.

## Desarrollo sin Docker

Todo se corre desde la raíz del repo:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
set -a; . ./.env; set +a
python entrypoint.py                                    # migra y levanta gunicorn
APP_PROCESS=jobs.<nombre> python entrypoint.py [args]   # migra y corre un job
python -m migrations.runner                             # solo migra
python -m commands.<nombre> [args]                      # corre un command (no migra)
```

### Commands contra otro entorno

`requirements-dev.txt` trae el CLI de python-dotenv para cargar un `.env` de forma
explícita, sin que el código lo cargue solo:

```bash
dotenv -f .env.prod run -- python -m commands.<nombre>
```

Los commands no migran: usan el esquema que tenga esa base. Corrélos desde el mismo
commit/tag que está desplegado, o una migración pendiente de tu rama puede hacerlos fallar.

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

- `test_migrations.py`: aplica todas las migraciones de `migrations/sql/` (y unas de muestra)
  sobre una base vacía. Si una migración tiene un error, falla en CI y no al arrancar
  los pods en producción (`entrypoint.py` migra al arrancar). También prueba el lock:
  espera y timeout, fila huérfana de `yoyo_lock`, y un proceso matado con SIGKILL a mitad
  de una migración (el siguiente arranque tiene que migrar en segundos).
- `test_services.py`: instancia cada servicio de los YAML (`get_all_services_names()`),
  con mocks para lo que conecta en `__init__`. Atrapa errores de tipeo en `class:` o
  argumentos que no coinciden, que el `ServiceProvider` solo detecta en el primer `get()`.
  Si agregás un servicio que conecta al construirse, sumá su patch en `NETWORK_PATCHES`.
- `test_entrypoint.py`: qué lanza cada `APP_PROCESS` (y que rechace cualquier otro) y la
  regla de dependencias (`core` no importa de `web`, `jobs`, `commands` ni Flask).
- `test_postgresql.py`, `test_redis.py`: los clientes de storage contra contenedores reales.

Fixtures disponibles:

- `postgres_container`: el contenedor de PostgreSQL.
- `postgres_env`: define `POSTGRES_HOST/PORT/USER/PASSWORD/DB` apuntando al contenedor.
- `db`: `services.get("storage.postgresql")`, resuelto por el `ServiceProvider` como en la app.
- `empty_database`: base nueva y vacía en el contenedor (`POSTGRES_DB` apunta a ella durante el test).
- `redis_container`, `redis_env` (`REDIS_URL`, `REDIS_PASSWORD`), `redis_admin` (cliente crudo).
- `cache`: `services.get("storage.redis")`, con la base de Redis vaciada antes y después de cada test.

`pytest.ini` añade la raíz al `sys.path`, así los tests importan igual que el código
(`from core.container import services`).

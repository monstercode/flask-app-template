# syntax=docker/dockerfile:1

# ---- Dependencias ----------------------------------------------------------
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install -r requirements.txt

# ---- Runtime ---------------------------------------------------------------
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PORT=8000

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

COPY --from=builder /opt/venv /opt/venv

WORKDIR /srv
# El código queda propiedad de root: el usuario de la app no puede modificarlo.
# /srv es la raíz de los imports: core, web, jobs y commands se importan desde aquí.
COPY gunicorn.conf.py entrypoint.py ./
COPY core/ ./core/
COPY web/ ./web/
COPY jobs/ ./jobs/
COPY commands/ ./commands/
COPY migrations/ ./migrations/

USER app
EXPOSE 8000

# Sin HEALTHCHECK aquí: la imagen también corre jobs (APP_PROCESS=jobs.<nombre>)
# que no levantan HTTP. El healthcheck del modo web está en docker-compose.yml.

# Aplica las migraciones y reemplaza el proceso por gunicorn (o por el job de APP_PROCESS).
# Los commands se corren sin migrar: docker compose run --rm --entrypoint python app -m commands.<nombre>
# Los argumentos de `docker run ... <args>` se pasan al proceso final.
ENTRYPOINT ["python", "/srv/entrypoint.py"]

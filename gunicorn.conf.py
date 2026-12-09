"""Configuración de gunicorn. Todo se puede ajustar por variables de entorno."""
import os

bind = f"0.0.0.0:{os.getenv('PORT', '8000')}"

# Workers = procesos; threads = hilos por worker (gthread). Regla orientativa:
# workers ≈ núcleos asignados al contenedor, threads 2-8 si la app es I/O bound.
# Mantener threads <= max_size del pool de PostgreSQL (storage.yaml).
workers = int(os.getenv("GUNICORN_WORKERS", "2"))
worker_class = "gthread"
threads = int(os.getenv("GUNICORN_THREADS", "4"))

timeout = int(os.getenv("GUNICORN_TIMEOUT", "30"))
graceful_timeout = int(os.getenv("GUNICORN_GRACEFUL_TIMEOUT", "30"))
keepalive = int(os.getenv("GUNICORN_KEEPALIVE", "5"))

# Recicla workers periódicamente para acotar fugas de memoria.
max_requests = int(os.getenv("GUNICORN_MAX_REQUESTS", "1000"))
max_requests_jitter = int(os.getenv("GUNICORN_MAX_REQUESTS_JITTER", "100"))

# Socket de control (gunicornc) desactivado: en un contenedor no se usa y
# fallaría al intentar crearse en el HOME del usuario sin privilegios.
control_socket_disable = True

# Heartbeat en memoria (evita bloqueos con /tmp sobre overlayfs en Docker).
worker_tmp_dir = "/dev/shm"

# La app ya loguea cada petición con su request id (master_logger).
accesslog = None
errorlog = "-"
loglevel = os.getenv("LOG_LEVEL", "info").lower()

# IPs de proxies cuyos X-Forwarded-* se aceptan (p.ej. la red del reverse proxy).
forwarded_allow_ips = os.getenv("FORWARDED_ALLOW_IPS", "127.0.0.1")

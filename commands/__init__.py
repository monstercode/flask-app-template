"""Commands: scripts que corre una persona, en local o con kubectl exec.

    python -m commands.<nombre> [args]      # desde la raíz del repo

No pasan por entrypoint.py, así que NO migran: usan el esquema que tenga la base.
Para correrlos contra otro entorno, cargá su .env de forma explícita:

    dotenv -f .env.prod run -- python -m commands.<nombre>

Solo importan de core (nunca de web).
"""

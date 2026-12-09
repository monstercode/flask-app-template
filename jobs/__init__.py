"""Jobs: procesos no interactivos que corren en el cluster (p.ej. CronJobs de Kubernetes).

Se lanzan con la misma imagen que la web, a través de entrypoint.py, que primero
aplica las migraciones:

    APP_PROCESS=jobs.<nombre>   ->   python -m jobs.<nombre>

Contrato de un job:
- Un módulo con main() y `if __name__ == "__main__": main()`.
- Idempotente: Kubernetes puede reintentarlo o correrlo dos veces.
- Exit code distinto de 0 si falla (sys.exit / excepción): así Kubernetes lo reintenta y alerta.
- Solo importa de core (nunca de web).
"""

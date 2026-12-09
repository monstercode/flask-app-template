# Migraciones (yoyo)

- `sql/`: los archivos de migración.
- `runner.py`: las aplica con un lock (ver «Migraciones y lock» en el README). `entrypoint.py`
  lo llama al arrancar la web o un job; a mano: `python -m migrations.runner`.

Los archivos de migración van en `sql/` y no aquí: yoyo toma como migración cualquier
`.py` o `.sql` de la carpeta, y ejecutaría `runner.py`.

- Nombre: `sql/AAAA_MM_DD_nombre_de_migracion.sql`, p.ej. `sql/2026_12_15_create_items.sql`.
  yoyo las aplica en orden alfabético, que con este prefijo es el orden cronológico. Dos
  migraciones del mismo día se ordenan por el nombre: si el orden importa, declaralo con
  `-- depends: 2026_12_15_create_items` en la primera línea.
- Rollback opcional: `sql/AAAA_MM_DD_nombre_de_migracion.rollback.sql`.
- Nunca modificar una migración ya aplicada: crear una nueva.
- Compatibles hacia atrás: durante un rolling update los pods viejos siguen usando la base.


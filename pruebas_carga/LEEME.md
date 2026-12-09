# Pruebas de rendimiento y concurrencia (scripts manuales)

La prueba oficial de RN-09 está en la suite (`python manage.py test core.tests.PruebasRN09Rendimiento`):
carga 100 equipos, 10.000 lecturas y 1.000 OT y mide el p95 del panel y de la búsqueda.
La de RQ-16 (asignaciones simultáneas) está en `core.tests.PruebasRQ16Concurrencia`.

Estos scripts sirven para repetir las mediciones del Informe 2 contra un servidor real:

1. Levantar el servidor: `python manage.py runserver 127.0.0.1:8765`
2. Rendimiento (30 usuarios × 10 solicitudes): `python pruebas_carga/carga.py`
3. Concurrencia (10 creaciones simultáneas de OT y 30 reportes): `python pruebas_carga/concurrencia.py db.sqlite3`

Otra URL: variable de entorno SIGA_URL.

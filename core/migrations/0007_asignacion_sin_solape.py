"""RQ-16: un equipo no puede tener dos asignaciones vigentes que se solapen, aunque se registren al mismo tiempo.

La regla la impone la base de datos, no solo la vista: si dos solicitudes pasan la validación a la vez,
la segunda inserción falla con IntegrityError.
- SQLite (desarrollo y avance): triggers BEFORE INSERT/UPDATE.
- PostgreSQL (si el despliegue final lo usa): restricción EXCLUDE con rangos de fechas.
Además imputa las OT existentes al contrato que tenía su equipo.
"""
# ¿POR QUÉ ASÍ? La regla 'sin asignaciones solapadas' se pone en la BASE DE DATOS y no solo en Python: si dos
# personas asignan el mismo equipo en el mismo segundo, ambas validaciones en Python dirían 'libre'; la base
# solo deja pasar a la primera. Se escribe para SQLite y PostgreSQL para no amarrarse a un solo motor.
from django.db import migrations  # Herramientas de migraciones

# SQL para SQLite: dos 'triggers' (reglas que la base ejecuta sola al insertar o modificar)
SQLITE_CREAR = [
    """
    CREATE TRIGGER IF NOT EXISTS asignacion_sin_solape_insert
    BEFORE INSERT ON core_asignacion
    WHEN NEW.estado = 'vigente' AND EXISTS (
        SELECT 1 FROM core_asignacion a
        WHERE a.activo_id = NEW.activo_id AND a.estado = 'vigente'
          AND a.desde <= NEW.hasta AND NEW.desde <= a.hasta
    )
    BEGIN
        SELECT RAISE(ABORT, 'UNIQUE constraint failed: asignacion solapada');
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS asignacion_sin_solape_update
    BEFORE UPDATE OF activo_id, desde, hasta, estado ON core_asignacion
    WHEN NEW.estado = 'vigente' AND EXISTS (
        SELECT 1 FROM core_asignacion a
        WHERE a.id <> NEW.id AND a.activo_id = NEW.activo_id AND a.estado = 'vigente'
          AND a.desde <= NEW.hasta AND NEW.desde <= a.hasta
    )
    BEGIN
        SELECT RAISE(ABORT, 'UNIQUE constraint failed: asignacion solapada');
    END;
    """,
]
# SQL para deshacer en SQLite
SQLITE_BORRAR = [
    "DROP TRIGGER IF EXISTS asignacion_sin_solape_insert;",
    "DROP TRIGGER IF EXISTS asignacion_sin_solape_update;",
]
# Equivalente en PostgreSQL: restricción EXCLUDE con rangos de fechas
POSTGRES_CREAR = [
    "CREATE EXTENSION IF NOT EXISTS btree_gist;",
    """ALTER TABLE core_asignacion ADD CONSTRAINT asignacion_sin_solape
       EXCLUDE USING gist (activo_id WITH =, daterange(desde, hasta, '[]') WITH &&)
       WHERE (estado = 'vigente');""",
]
POSTGRES_BORRAR = ["ALTER TABLE core_asignacion DROP CONSTRAINT IF EXISTS asignacion_sin_solape;"]  # Deshacer en PostgreSQL


# ¿POR QUÉ ASÍ? Ayudante para ejecutar varias sentencias SQL seguidas con el schema_editor de Django (respeta la
# transacción de la migración).
def _ejecutar(schema_editor, sentencias):  # Ejecuta una lista de sentencias SQL
    for sql in sentencias:  # Por cada sentencia...
        schema_editor.execute(sql)  # ...la ejecuta


# ¿POR QUÉ ASÍ? Se pregunta el motor de base (vendor) y se crea la regla equivalente en cada uno: triggers en SQLite y
# EXCLUDE en PostgreSQL. Así el proyecto no queda amarrado a SQLite si el despliegue final cambia de motor. Además se
# completa el contrato de las OT antiguas que no lo tenían.
def crear(apps, schema_editor):  # Al aplicar la migración
    vendor = schema_editor.connection.vendor  # ¿Qué motor de base es?
    if vendor == "sqlite":  # Si es SQLite...
        _ejecutar(schema_editor, SQLITE_CREAR)  # ...crea los triggers
    elif vendor == "postgresql":  # Si es PostgreSQL...
        _ejecutar(schema_editor, POSTGRES_CREAR)  # ...crea la restricción
    OrdenTrabajo = apps.get_model("core", "OrdenTrabajo")  # Tabla de OT tal como estaba en esta migración
    for ot in OrdenTrabajo.objects.filter(contrato__isnull=True).select_related("activo"):  # OT sin contrato...
        if ot.activo.contrato_id:  # ...si su equipo tiene contrato...
            ot.contrato_id = ot.activo.contrato_id  # ...se le asigna
            ot.save(update_fields=["contrato"])  # ...y se guarda


# ¿POR QUÉ ASÍ? Toda migración con SQL propio debe poder REVERTIRSE (migrate core 0006): por eso borrar() elimina
# exactamente lo que crear() agregó.
def borrar(apps, schema_editor):  # Al revertir la migración
    vendor = schema_editor.connection.vendor  # Motor de base
    if vendor == "sqlite":  # SQLite...
        _ejecutar(schema_editor, SQLITE_BORRAR)  # ...borra los triggers
    elif vendor == "postgresql":  # PostgreSQL...
        _ejecutar(schema_editor, POSTGRES_BORRAR)  # ...borra la restricción


# ¿POR QUÉ ASÍ? RunPython(crear, borrar): se usa código Python (y no RunSQL directo) porque el SQL depende del motor
# de base de datos y hay que elegirlo al momento de aplicar.
class Migration(migrations.Migration):  # La migración
    dependencies = [("core", "0006_avance_emse")]  # Va después de la 0006
    operations = [migrations.RunPython(crear, borrar)]  # Ejecuta crear() al aplicar y borrar() al revertir

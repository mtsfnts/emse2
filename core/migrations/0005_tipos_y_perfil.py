"""Tipo de equipo pasa de texto libre a tabla configurable (RQ-08) y el perfil admite varios contratos (RQ-04).
Conserva los datos existentes: cada texto de tipo se convierte en un TipoEquipo y el contrato único del
perfil pasa a la lista de contratos."""
# MIGRACIÓN (escrita con ayuda de 'makemigrations' y completada a mano para convertir los datos existentes).
# Es el 'historial de cambios' de la base de datos: 'migrate' aplica estos pasos en orden y deja las tablas
# iguales en cualquier computador. Una vez aplicada no se modifica: los cambios nuevos van en otra migración.
# ¿POR QUÉ ASÍ? Migraciones y no un script SQL suelto: quedan versionadas junto al código, se aplican solas en orden
# y permiten pasar de SQLite a PostgreSQL sin reescribir el SQL (gestión de configuración).
import django.db.models.deletion
from django.db import migrations, models

import core.rut


# ¿POR QUÉ ASÍ? Migración de DATOS (RunPython): el tipo pasaba de texto libre a tabla. En vez de borrar y pedir que se
# carguen de nuevo, se convierte cada texto en un TipoEquipo para no perder la información existente.
def tipos_desde_texto(apps, schema_editor):
    # apps.get_model da la tabla TAL COMO ERA en esta migración (no la de models.py actual, que puede haber cambiado).
    Activo = apps.get_model("core", "Activo")
    TipoEquipo = apps.get_model("core", "TipoEquipo")  # Tabla nueva de tipos de equipo
    for activo in Activo.objects.all():  # Por cada equipo existente...
        # ...normaliza el texto que tenía ("grúa " -> "Grúa") para no crear tipos duplicados por mayúsculas o espacios
        nombre = (activo.tipo or "Sin tipo").strip().capitalize()
        tipo, _ = TipoEquipo.objects.get_or_create(nombre=nombre)  # Crea el tipo solo si no existe
        activo.tipo_equipo = tipo  # Enlaza el equipo con su tipo nuevo
        activo.save(update_fields=["tipo_equipo"])  # Guarda solo esa columna


# ¿POR QUÉ ASÍ? Mismo criterio: el contrato único del perfil se copia a la lista de contratos antes de eliminar la
# columna vieja, así ningún operador pierde acceso a sus equipos al actualizar.
def contratos_desde_contrato(apps, schema_editor):
    PerfilUsuario = apps.get_model("core", "PerfilUsuario")  # Perfil tal como era en esta migración
    for perfil in PerfilUsuario.objects.exclude(contrato__isnull=True):  # Perfiles que tenían un contrato...
        perfil.contratos.add(perfil.contrato)  # ...lo pasan a la lista nueva de contratos (varios por persona)


# ¿POR QUÉ ASÍ? Orden de las operaciones: primero crear las tablas y columnas nuevas, luego copiar los datos
# (RunPython) y al final quitar las columnas viejas. Si se quitaran antes, los datos se perderían.
class Migration(migrations.Migration):

    dependencies = [("core", "0004_perfil_usuario")]

    operations = [
        migrations.CreateModel(
            name="TipoDocumento",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("nombre", models.CharField(max_length=60, unique=True)),
                ("activo", models.BooleanField(default=True, verbose_name="Vigente")),
            ],
            options={"verbose_name": "tipo de documento", "verbose_name_plural": "tipos de documento", "ordering": ["nombre"]},
        ),
        migrations.CreateModel(
            name="TipoEquipo",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("nombre", models.CharField(max_length=60, unique=True)),
                ("activo", models.BooleanField(default=True, verbose_name="Vigente")),
                ("documentos_exigidos", models.ManyToManyField(
                    blank=True, related_name="tipos_equipo", to="core.tipodocumento",
                    help_text="Documentos que deben estar aprobados y vigentes para asignar un equipo de este tipo.")),
            ],
            options={"verbose_name": "tipo de equipo", "verbose_name_plural": "tipos de equipo", "ordering": ["nombre"]},
        ),
        migrations.AddField(
            model_name="activo", name="tipo_equipo",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="core.tipoequipo"),
        ),
        migrations.RunPython(tipos_desde_texto, migrations.RunPython.noop),
        migrations.RemoveField(model_name="activo", name="tipo"),
        migrations.RenameField(model_name="activo", old_name="tipo_equipo", new_name="tipo"),
        migrations.AlterField(
            model_name="activo", name="tipo",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="activos", to="core.tipoequipo"),
        ),
        migrations.AddField(
            model_name="perfilusuario", name="rut",
            field=models.CharField(blank=True, max_length=12, null=True, unique=True, validators=[core.rut.validar_rut], verbose_name="RUT"),
        ),
        migrations.AddField(
            model_name="perfilusuario", name="contratos",
            field=models.ManyToManyField(blank=True, related_name="usuarios", to="core.contrato"),
        ),
        migrations.AlterField(
            model_name="perfilusuario", name="contrato",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="core.contrato"),
        ),
        migrations.RunPython(contratos_desde_contrato, migrations.RunPython.noop),
        migrations.RemoveField(model_name="perfilusuario", name="contrato"),
    ]

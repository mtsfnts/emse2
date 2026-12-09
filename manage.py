#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os  # Para leer y fijar variables de entorno
import sys  # Para leer lo que se escribió en la terminal (sys.argv)


# ¿POR QUÉ ASÍ? Archivo estándar generado por Django (django-admin startproject): se deja tal cual porque es el punto
# de entrada de todos los comandos (runserver, migrate, test, cargar_demo). Modificarlo no aporta y confunde a quien
# conoce Django.
def main():
    """Run administrative tasks."""
    # Indica a Django qué archivo de configuración usar (emse/settings.py), salvo que ya venga definido.
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'emse.settings')
    try:  # Intenta cargar Django...
        from django.core.management import execute_from_command_line
    except ImportError as exc:  # ...si no está instalado (o no se activó el entorno virtual), muestra un mensaje claro
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    # Ejecuta el comando escrito: runserver, migrate, test, cargar_demo, tareas_programadas...
    execute_from_command_line(sys.argv)


# Solo se ejecuta main() cuando se corre 'python manage.py ...' (no al importar este archivo).
if __name__ == '__main__':
    main()

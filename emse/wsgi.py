"""
WSGI config for emse project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/6.1/howto/deployment/wsgi/
"""

# ¿POR QUÉ ASÍ? Archivo estándar de Django para servidores WSGI (gunicorn, Apache mod_wsgi, waitress en Windows).
# Es el punto de entrada en producción: 'runserver' es solo para desarrollo y no debe usarse con usuarios reales.
import os  # Variables de entorno

from django.core.wsgi import get_wsgi_application  # Crea la aplicación para servidores WSGI (gunicorn)

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'emse.settings')  # Qué configuración usar

application = get_wsgi_application()  # La aplicación que arranca el servidor

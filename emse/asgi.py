"""
ASGI config for emse project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/6.1/howto/deployment/asgi/
"""

# ¿POR QUÉ ASÍ? Archivo estándar de Django para servidores ASGI (asíncronos, ej. uvicorn/daphne). El prototipo no lo
# usa (todo es síncrono), pero se deja porque es parte de la plantilla de Django y permite cambiar de servidor después.
import os  # Variables de entorno

from django.core.asgi import get_asgi_application  # Crea la aplicación para servidores ASGI

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'emse.settings')  # Qué configuración usar

application = get_asgi_application()  # La aplicación que arranca el servidor

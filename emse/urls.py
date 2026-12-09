from django.contrib import admin  # Admin técnico de Django
from django.urls import include, path  # include: suma las rutas de la app; path: une URL y vista

from core.views import archivo_privado  # Vista Proxy de archivos privados

# Rutas de todo el proyecto
# ¿POR QUÉ ASÍ? Este archivo solo reparte: /admin/ al admin técnico, /archivos/ al Proxy de archivos y todo lo demás a
# core/urls.py. Así las rutas de la aplicación viven junto a sus vistas y este archivo casi nunca cambia.
# Los archivos subidos NO se sirven con static()/MEDIA_URL (lo típico en Django): eso los dejaría públicos para
# cualquiera que adivine la dirección. Se entregan solo a través de archivo_privado (enlace firmado + permiso).
urlpatterns = [
    # Admin técnico de Django: solo soporte y, en v2.2, solo consulta para los datos de la operación.
    path("admin/", admin.site.urls),
    # Archivos subidos: nunca se publican como estáticos. Solo con enlace firmado, personal y temporal (RN-06).
    path("archivos/<str:token>/", archivo_privado, name="archivo_privado"),
    # Todas las demás direcciones las resuelve la app core (core/urls.py).
    path("", include("core.urls")),
]

# ¿POR QUÉ ASÍ? Página 403 propia: explica en palabras simples que no tiene permiso y ofrece volver, en vez de la
# página en blanco de Django. Así un usuario que entra por un enlace antiguo no cree que el sistema está caído.
handler403 = "core.views.acceso_denegado"  # Página propia para el error 403

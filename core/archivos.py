"""RN-06: los archivos subidos (fotos de entrega, evidencias de OT, documentos y manuales) se guardan fuera de
la carpeta pública y solo se abren con un enlace firmado que:
  1. pertenece a una cuenta (no sirve desde otra sesión),
  2. vence a los ARCHIVO_ENLACE_SEGUNDOS, y
  3. se vuelve a autorizar contra el objeto al abrirlo (el operador solo ve los equipos de su contrato).

Ingeniería de Software · patrón Proxy de protección (GoF): el enlace firmado reemplaza a la ruta real del archivo
y views.archivo_privado() decide si entregarlo. Confidencialidad de la tríada CIA.
"""
from django.conf import settings  # Configuración (tiempo de vencimiento del enlace)
from django.core import signing  # signing: firma y verifica textos con la clave secreta
from django.urls import reverse  # reverse: arma la URL de la vista archivo_privado

# 'Sal' = texto extra que se mezcla en la firma, para que estos enlaces no sirvan en otra parte del sistema.
SAL = "siga-emse-archivo"


# Crea el enlace firmado de un archivo para un usuario.
# ¿POR QUÉ ASÍ? Enlace firmado con la clave secreta de Django: si alguien cambia una letra del enlace, la firma ya
# no calza y se rechaza. Incluye el usuario: un enlace copiado no le sirve a otra persona.
def firmar(ruta, usuario):
    # Guarda la ruta y el id del usuario dentro de un texto firmado con la SECRET_KEY: si alguien lo modifica, la firma deja de valer.
    token = signing.dumps({"r": ruta, "u": usuario.pk}, salt=SAL, compress=True)
    # Devuelve la dirección /archivo/<token>/.
    return reverse("archivo_privado", args=[token])


# Revisa un enlace firmado.
# ¿POR QUÉ ASÍ? Proxy de protección, parte 1: el enlace va FIRMADO con la SECRET_KEY (django.core.signing), vence a
# los 10 minutos y pertenece a UNA cuenta. Si alguien copia el enlace, a otra persona no le sirve, y si lo guarda,
# deja de funcionar. Se usa la firma de Django (no un token propio guardado en la base) porque no necesita tabla ni
# limpieza de tokens vencidos.
def verificar(token, usuario):
    """Devuelve la ruta del archivo o lanza signing.SignatureExpired / signing.BadSignature / PermissionError."""
    # Comprueba la firma y que no hayan pasado más de 10 minutos (ARCHIVO_ENLACE_SEGUNDOS). Si no, lanza un error.
    datos = signing.loads(token, salt=SAL, max_age=settings.ARCHIVO_ENLACE_SEGUNDOS)
    # Si el enlace es de otra persona, se rechaza.
    if datos.get("u") != usuario.pk:
        raise PermissionError("El enlace pertenece a otra cuenta.")  # El enlace es válido, pero de otra persona: se niega
    # Todo bien: devuelve la ruta del archivo.
    return datos["r"]

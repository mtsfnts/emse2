"""Avisos en la plataforma y correo (RQ-23, RQ-24).

- Cada aviso se guarda en la plataforma y además se envía por correo: el correo complementa, no reemplaza.
- Los correos van en texto y HTML simple, sin archivos adjuntos, y solo con datos que la pantalla mostraría
  a ese destinatario. Sus enlaces apuntan a pantallas que exigen sesión.
- `clave` evita repetir el mismo aviso (por ejemplo, un documento por vencer se avisa una vez).

Ingeniería de Software · disponibilidad (CIA): si el servidor de correo no responde, el error se registra
en el log y el aviso igual queda en la plataforma; el sistema no se cae por una falla externa.
"""
import logging  # logging: deja registro de errores (por ejemplo, si el correo falla)

from django.conf import settings  # Configuración (servidor de correo, dirección del sitio)
from django.contrib.auth import get_user_model  # Modelo de usuario
from django.core.mail import EmailMultiAlternatives  # Correo con versión texto y HTML
# IntegrityError: choque con una restricción de la base; transaction: todo o nada
from django.db import IntegrityError, transaction
from django.db.models import Q  # Q: combinar condiciones con 'o' (|)
from django.template.loader import render_to_string  # Arma el texto del correo desde una plantilla

from .models import Aviso  # Tabla de avisos de la plataforma

# Registro de errores del correo (aparecen en la terminal).
log = logging.getLogger("core.correo")


# Busca los usuarios ACTIVOS que tienen ciertos roles (y, opcional, que trabajan en un contrato).
# ¿POR QUÉ ASÍ? Se buscan los destinatarios por ROL (grupo) y no por nombre: si entra o sale alguien de Mantenimiento,
# los avisos le llegan o le dejan de llegar solos. Solo cuentas activas (una cuenta desactivada no recibe información)
# y distinct() para no enviar dos veces a quien cumple por dos lados.
def usuarios_con_rol(*roles, contrato=None):
    User = get_user_model()  # Modelo de usuario
    # Usuarios de esos grupos...
    filtro = Q(groups__name__in=roles)
    # ...el superusuario cuenta como Administrador...
    if "Administrador" in roles:
        filtro |= Q(is_superuser=True)  # El superusuario también recibe los avisos
    # ...solo cuentas activas...
    qs = User.objects.filter(filtro, is_active=True)
    # ...y si se indica contrato, solo quienes trabajan en él.
    if contrato is not None:
        qs = qs.filter(perfil__contratos=contrato)  # Solo quienes trabajan en ese contrato
    # distinct() evita repetir a alguien que cumple por dos lados.
    return qs.distinct()


# Convierte '/activos/5/' en 'http://sitio/activos/5/' para los enlaces de los correos.
# ¿POR QUÉ ASÍ? Los correos necesitan dirección completa (https://sitio/...) porque se abren fuera del sistema. La
# dirección base sale de settings.SITE_URL para cambiarla en el .env sin tocar el código.
def url_absoluta(ruta):
    if not ruta or ruta.startswith("http"):  # Si ya es completa (o vacía)...
        return ruta  # ...se devuelve igual
    return settings.SITE_URL + ruta  # Le antepone la dirección del sitio (para que el enlace sirva desde el correo)


# ENVÍA UN CORREO en texto y en HTML (sin archivos adjuntos).
# ¿POR QUÉ ASÍ? El correo se envía en texto y en HTML (EmailMultiAlternatives): el HTML se ve mejor y el texto sirve
# en clientes de correo simples. NUNCA se adjuntan archivos ni fotos: el correo es solo un aviso con enlace, y el
# detalle se ve en SIGA con sesión y permisos (un adjunto reenviado se escapa del control de acceso). Si el envío
# falla, no se cae la operación (el aviso igual queda dentro de la plataforma).
def enviar_correo(direcciones, titulo, lineas, url="", saludo="", nota=""):
    """Envía un correo de texto + HTML simple. Nunca adjunta archivos. Devuelve True si se envió."""
    # Quita direcciones vacías; si no queda ninguna, no envía.
    direcciones = [d for d in direcciones if d]
    if not direcciones:  # Sin destinatarios...
        return False  # ...no se envía
    # Datos para armar el correo con las plantillas de templates/core/correo/.
    contexto = {"titulo": titulo, "lineas": lineas, "url": url_absoluta(url), "saludo": saludo, "nota": nota}
    texto = render_to_string("core/correo/aviso.txt", contexto)  # Versión texto plano del correo
    html = render_to_string("core/correo/aviso.html", contexto)  # Versión HTML del correo
    # Arma el correo con el prefijo [SIGA EMSE] en el asunto.
    correo = EmailMultiAlternatives(settings.EMAIL_SUBJECT_PREFIX + titulo, texto, settings.DEFAULT_FROM_EMAIL, direcciones)
    correo.attach_alternative(html, "text/html")  # Adjunta la versión HTML
    # Intenta enviarlo...
    try:
        correo.send()  # Envía
        return True  # Salió bien
    # ...si el servidor de correo falla, NO se cae el sistema: se anota el error y el aviso igual queda en la plataforma.
    except Exception as error:  # el buzón no disponible no debe impedir la operación; el aviso queda en la plataforma
        # Si el servidor de correo falla, queda en el registro...
        log.warning("No se pudo enviar el correo «%s» a %s: %s", titulo, direcciones, error)
        return False  # ...pero la aplicación sigue funcionando (el aviso de la plataforma ya quedó)


# CREA UN AVISO para cada usuario (en la plataforma) y le envía el correo.
# ¿POR QUÉ ASÍ? Doble canal (aviso en la plataforma + correo): el aviso queda guardado aunque el correo falle o
# llegue a spam. La 'clave' evita mandar el mismo aviso dos veces.
def notificar(evento, usuarios, titulo, lineas, url="", clave="", **extra):
    """Crea el aviso en la plataforma para cada usuario y le envía el correo. Devuelve los avisos nuevos."""
    nuevos = []  # Lista de avisos creados
    # Arma el texto del aviso: 'Equipo: CM-01', 'Lectura actual: 9.620 km'...
    texto = "\n".join(f"{etiqueta}: {valor}" for etiqueta, valor in lineas)
    # Por cada usuario:
    for usuario in usuarios:
        try:  # Intenta crear el aviso
            # intenta crear el aviso...
            with transaction.atomic():
                # Crea el aviso en la base
                # v2.3: **extra guarda remitente, alcance, contrato o rol (avisos escritos por personas o a una faena).
                aviso = Aviso.objects.create(
                    usuario=usuario, evento=evento, titulo=titulo, texto=texto, url=url, clave=clave, **extra
                )
        # ...si ya existe uno con la misma clave (la base de datos lo impide), se salta: nunca se repite.
        except IntegrityError:
            continue  # ya avisado (misma clave)
        saludo = f"Hola, {usuario.first_name or usuario.username}."  # Saludo con el nombre
        # Envía el correo y, si salió, lo marca como enviado.
        if enviar_correo([usuario.email], titulo, lineas, url, saludo):
            Aviso.objects.filter(pk=aviso.pk).update(correo_enviado=True)  # Marca que el correo salió
        nuevos.append(aviso)  # Lo agrega a la lista
    return nuevos  # Devuelve los avisos creados

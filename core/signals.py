"""Observadores de SIGA EMSE (patrón Observer, GoF).

1. Evento 1 (umbral preventivo): al registrar una lectura, la vista emite la señal `lectura_registrada`
   (el sujeto) y no sabe quién la escucha. El receptor `avisar_umbral_al_registrar_lectura` avisa a
   Mantenimiento si el equipo acaba de cruzar su umbral de aviso. Agregar otra reacción (por ejemplo,
   recalcular un indicador) es conectar otro receptor, sin tocar la vista. Es lo propuesto en el informe (6.6)
   y cierra la solicitud de cambio CR-002.
2. Evento 8: aviso al titular cuando cambia su contraseña o su correo (al cambiar el correo, también a la
   dirección anterior). Aquí el sujeto es el modelo User y Django notifica a los receptores (pre_save /
   post_save) cada vez que se guarda un usuario. La recuperación con enlace de un solo uso la envía la vista.

Los receptores se registran en CoreConfig.ready() (core/apps.py)."""
# signals.py = los OBSERVADORES: funciones que 'escuchan' un evento y reaccionan, sin que quien produce el evento las conozca.
# 
from django.contrib.auth import get_user_model
# Señales que trae Django: antes (pre_save) y después (post_save) de guardar
from django.db.models.signals import post_save, pre_save
from django.dispatch import Signal, receiver  # Signal: crear una señal propia; receiver: conectar una función a una señal
from django.urls import reverse  # reverse: obtiene la URL a partir del nombre de la ruta

from .notificaciones import enviar_correo, notificar  # Funciones para avisar en la plataforma y por correo

User = get_user_model()  # El modelo de usuario que usa el proyecto

# Sujeto del Observer de lecturas. Argumentos: lectura, activo (ya con su lectura vigente actualizada) y
# avisaba_antes (si el equipo ya estaba sobre el umbral antes de esta lectura).
# Se crea la señal (el 'timbre'). views.py la hace sonar con lectura_registrada.send(...).
# CONCEPTO · Señal (Signal): un 'aviso' que una parte del código emite con .send() y que otras partes escuchan con
#   @receiver, sin conocerse entre sí. Es la forma que tiene Django de implementar el patrón Observer.
lectura_registrada = Signal()


# ¿POR QUÉ ASÍ? Este receptor 'escucha' la señal lectura_registrada (Observer). La vista no lo llama directo:
# así se pueden agregar más reacciones a una lectura sin modificar la vista.
# OBSERVADOR 1: decide si hay que avisar a Mantenimiento por el umbral.
# @receiver conecta esta función a la señal: cada vez que suena, se ejecuta.
@receiver(lectura_registrada)
def avisar_umbral_al_registrar_lectura(sender, lectura, activo, avisaba_antes, **kwargs):
    """Avisa a Mantenimiento solo cuando la lectura hace cruzar el umbral y no hay OT preventiva abierta."""
    # Se importa aquí adentro para evitar un ciclo de importaciones al arrancar.
    from . import servicios  # import diferido: servicios depende de modelos que se cargan después

    # Avisa solo si: llegó al umbral, no tiene OT preventiva abierta y ANTES de esta lectura todavía no había llegado.
    if activo.requiere_aviso and not activo.tiene_ot_preventiva_abierta and not avisaba_antes:
        servicios.aviso_umbral(activo)  # ...el servicio decide si crea el aviso (y lo manda por correo)


# OBSERVADOR 2 (antes de guardar un usuario): recuerda el correo anterior y si cambió la contraseña.
# ¿POR QUÉ ASÍ? Patrón Observer en dos tiempos: pre_save recuerda el correo ANTERIOR y si cambió la clave (después de
# guardar ya no se puede saber), y post_save avisa. Así el aviso de seguridad sale sin importar DESDE DÓNDE se cambió
# la cuenta (Mi cuenta, recuperación, admin), sin repetir código en cada vista.
@receiver(pre_save, sender=User)
def recordar_datos_anteriores(sender, instance, **kwargs):
    # Por defecto, sin correo anterior.
    instance._correo_anterior = None
    # set_password() deja la clave en _password; la actualización automática del hash al ingresar no lo hace
    instance._cambio_clave = instance.pk is not None and getattr(instance, "_password", None) is not None
    # Si es un usuario que ya existía, busca su correo guardado...
    if instance.pk:
        # Correo que tenía guardado en la base
        anterior = User.objects.filter(pk=instance.pk).values_list("email", flat=True).first()
        # ...y si es distinto al nuevo, lo recuerda.
        if anterior is not None and anterior != instance.email:
            instance._correo_anterior = anterior  # Se guarda en el objeto para usarlo en post_save


# OBSERVADOR 3 (después de guardar un usuario): avisa si cambió su contraseña o su correo.
# ¿POR QUÉ ASÍ? Se avisa al correo NUEVO y también al ANTERIOR: si alguien robó la sesión y cambió el correo, el dueño
# real se entera en su correo de siempre. No se avisa al crear la cuenta ni al cargar datos de prueba (raw).
@receiver(post_save, sender=User)
def avisar_cambios_de_cuenta(sender, instance, created, **kwargs):
    # Si el usuario es nuevo, no se avisa nada.
    if created or kwargs.get("raw"):
        return  # Termina: no hay nada que avisar
    # Si cambió la contraseña: aviso en la plataforma y por correo.
    if getattr(instance, "_cambio_clave", False):
        # Evento 8 = cambios de cuenta
        notificar(8, [instance], "Se cambió la contraseña de su cuenta",
                  [("Cuenta", instance.username),
                   ("Qué hacer", "Si no fue usted, avise de inmediato al administrador del sistema.")],
                  reverse("login"))
    anterior = getattr(instance, "_correo_anterior", None)  # Correo anterior (si cambió)
    # Si cambió el correo: aviso al correo nuevo...
    if anterior is not None:
        # Datos del aviso
        lineas = [("Cuenta", instance.username), ("Correo nuevo", instance.email or "(sin correo)"),
                  ("Qué hacer", "Si no fue usted, avise de inmediato al administrador del sistema.")]
        # Aviso en la plataforma y correo a la dirección nueva
        notificar(8, [instance], "Se cambió el correo de su cuenta", lineas, reverse("login"))
        # ...y también al correo ANTERIOR (por si alguien le robó la cuenta y cambió el correo).
        if anterior:
            # Correo a la dirección antigua
            enviar_correo([anterior], "Se cambió el correo de su cuenta", lineas, reverse("login"),
                          saludo=f"Hola, {instance.first_name or instance.username}.",
                          nota="Recibe este aviso porque esta era la dirección registrada en la cuenta.")

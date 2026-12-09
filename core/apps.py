from django.apps import AppConfig  # Clase base de configuración de una app


# ¿POR QUÉ ASÍ? AppConfig es el lugar que Django ofrece para configurar la aplicación al arrancar. BigAutoField como
# clave primaria (entero de 64 bits) para que los números de registro no se agoten aunque la auditoría crezca por
# años.
class CoreConfig(AppConfig):  # Configuración de la app 'core'
    name = "core"  # Nombre interno de la app
    verbose_name = "SIGA EMSE"  # Nombre que se ve en el admin
    default_auto_field = "django.db.models.BigAutoField"  # Claves primarias enteras grandes (no se agotan)

    # ¿POR QUÉ ASÍ? Los receptores del Observer (signals.py) se importan en ready() porque es el momento en que Django
    # ya cargó todos los modelos. Importarlos antes (por ejemplo en models.py) causaría importaciones circulares o que
    # las señales no se conecten.
    def ready(self):  # Se ejecuta al iniciar Django
        from . import signals  # noqa: F401  (avisos de cambio de contraseña y correo)

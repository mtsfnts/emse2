"""
Configuración de SIGA EMSE (Django 6.1).

Toda la configuración y los secretos se leen de variables de entorno o de un archivo .env que NO se sube
al repositorio (RN-08). Copie .env.example a .env y ajuste los valores.

Ingeniería de Software: este archivo concentra las decisiones de seguridad (contraseñas Argon2id, sesión de
30 minutos, bloqueo tras 5 intentos, cookies seguras y HTTPS en producción) y de configuración (base de datos,
zona horaria de Chile). Cambiar SQLite por PostgreSQL es editar DATABASES, sin tocar el resto (CR-001).
"""

import os  # Variables de entorno
import sys  # Para saber si se están corriendo las pruebas
from pathlib import Path  # Rutas de archivos

from django.core.management.utils import get_random_secret_key  # Genera claves secretas aleatorias

BASE_DIR = Path(__file__).resolve().parent.parent  # Carpeta raíz del proyecto


# Lee el archivo .env (configuración secreta que NO se sube a GitHub) y carga sus valores.
# ¿POR QUÉ ASÍ? Lector de .env propio de pocas líneas en vez de instalar python-dotenv: una dependencia menos. Las
# variables del sistema tienen prioridad (setdefault), así en un servidor se pueden definir sin archivo. Los secretos
# (clave, correo) quedan fuera del código y del repositorio (.gitignore).
def _cargar_env(ruta):
    """Lector mínimo de .env (CLAVE=valor). Las variables ya definidas en el entorno tienen prioridad."""
    if not ruta.exists():  # Si no hay archivo .env...
        return  # ...no hace nada
    for linea in ruta.read_text(encoding="utf-8").splitlines():  # Recorre cada línea del .env
        linea = linea.strip()  # Quita espacios
        if not linea or linea.startswith("#") or "=" not in linea:
            continue  # Salta líneas vacías o comentarios
        clave, valor = linea.split("=", 1)  # Separa CLAVE y valor
        os.environ.setdefault(clave.strip(), valor.strip().strip('"').strip("'"))  # La guarda solo si no estaba definida


# Carga el .env que está en la carpeta del proyecto.
_cargar_env(BASE_DIR / ".env")


# Atajos para leer una configuración (con valor por defecto) o un sí/no.
# ¿POR QUÉ ASÍ? Los secretos (clave, correo) viven en .env y no en el código: si el código se sube a GitHub, la
# clave no se filtra (RN-08). Alternativa descartada: escribirlos aquí, porque cualquiera con el repositorio los vería.
def env(clave, defecto=""):
    return os.environ.get(clave, defecto)  # Valor de la variable o el valor por defecto


# ¿POR QUÉ ASÍ? Las variables de entorno siempre son TEXTO; esta función convierte '1', 'true', 'si' en verdadero para
# no equivocarse con DEBUG='False' (que como texto no vacío sería verdadero en Python).
def env_bool(clave, defecto=False):  # Lee una variable de sí/no
    # '1', 'true', 'si' cuentan como verdadero
    return env(clave, "1" if defecto else "0").lower() in ("1", "true", "si", "sí", "yes")


# ¿Se están corriendo las pruebas? (python manage.py test)
PRUEBAS = len(sys.argv) > 1 and sys.argv[1] == "test"

# DEBUG muestra errores detallados: solo en desarrollo, NUNCA en producción.
DEBUG = env_bool("DJANGO_DEBUG", False)
# Clave secreta con la que Django firma sesiones y enlaces. Viene del .env.
SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY:  # Si no se definió una clave...
    # En producción, si falta la clave, el sistema no arranca (es más seguro que arrancar con una clave débil).
    if not DEBUG and not PRUEBAS:
        # ...en producción es obligatoria: se detiene
        raise RuntimeError("Defina DJANGO_SECRET_KEY en el archivo .env (vea .env.example).")
    # Solo desarrollo o pruebas: clave aleatoria guardada en un archivo local ignorado por git
    _archivo_clave = BASE_DIR / ".clave_local"
    if PRUEBAS:  # En pruebas...
        SECRET_KEY = get_random_secret_key()  # ...una clave temporal
    else:
        if not _archivo_clave.exists():  # En desarrollo, si no existe el archivo de clave local...
            _archivo_clave.write_text(get_random_secret_key(), encoding="utf-8")  # ...se crea una al azar
        SECRET_KEY = _archivo_clave.read_text(encoding="utf-8").strip()  # ...y se usa

# Dominios desde los que se puede abrir el sistema.
ALLOWED_HOSTS = [h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",") if h.strip()]
# Orígenes de confianza para CSRF (cuando hay proxy o dominio propio)
CSRF_TRUSTED_ORIGINS = [o.strip() for o in env("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

# URL pública del sistema, usada en los enlaces de los correos (los enlaces exigen sesión)
SITE_URL = env("SITE_URL", "http://127.0.0.1:8000").rstrip("/")

# Aplicaciones instaladas: las de Django (login, sesiones, mensajes...) y la nuestra, 'core'.
# ¿POR QUÉ ASÍ? Django y no Flask o Node: Django trae listo login, permisos por grupo, formularios con validación,
# protección CSRF/XSS, admin y ORM. Con Flask habríamos tenido que armar todo eso a mano, y el equipo ya sabía Python (Back End).
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "core.apps.CoreConfig",
]

# MIDDLEWARE: filtros por los que pasa CADA petición, en orden. Aquí van varias protecciones:
# CONCEPTO · MIDDLEWARE: capas por las que pasa CADA petición antes y después de la vista (sesión, CSRF,
#   usuario conectado, mensajes, protección contra clickjacking). El orden importa.
MIDDLEWARE = [
    # seguridad general (HTTPS, cabeceras),
    "django.middleware.security.SecurityMiddleware",
    # sesiones (recordar quién inició sesión),
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    # protección CSRF (rechaza formularios enviados desde otro sitio),
    "django.middleware.csrf.CsrfViewMiddleware",
    # identifica al usuario de la sesión,
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # mensajes de colores (verde, azul, amarillo, rojo),
    "django.contrib.messages.middleware.MessageMiddleware",
    # y evita que otra página muestre el sistema dentro de un marco (clickjacking).
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# Archivo de direcciones principal.
ROOT_URLCONF = "emse.urls"

# Configuración de los HTML (templates).
# CONCEPTO · TEMPLATES: dónde están las plantillas HTML y qué variables reciben todas (context_processors).
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                # Agrega el rol del usuario a todas las páginas (para armar el menú).
                "core.context_processors.rol_usuario",
            ],
        },
    },
]

WSGI_APPLICATION = "emse.wsgi.application"  # Punto de entrada para el servidor web (gunicorn, etc.)

# Base de datos: SQLite (decisión del Informe 2). Transacciones IMMEDIATE serializan "comprobar y crear".
# BASE DE DATOS. Para usar PostgreSQL bastaría cambiar ENGINE y los datos de conexión aquí, sin tocar el resto (CR-001).
DATABASES = {
    "default": {
        # ¿POR QUÉ ASÍ? SQLite y no PostgreSQL/MySQL: para un prototipo no necesita instalar un servidor de base de datos
        # (la base es un solo archivo) y cualquiera lo levanta en 2 comandos. El ORM de Django hace que pasar a PostgreSQL sea
        # cambiar solo estas líneas (CR-001). Límite conocido: SQLite admite un escritor a la vez; basta para el volumen del prototipo (ver evidencias/concurrencia.json).
        "ENGINE": "django.db.backends.sqlite3",
        # El archivo de la base es db.sqlite3.
        "NAME": env("SQLITE_RUTA", str(BASE_DIR / "db.sqlite3")),
        # IMMEDIATE: las escrituras se hacen de a una (evita choques cuando dos guardan al mismo tiempo); espera hasta 20 s.
        # ¿POR QUÉ ASÍ? IMMEDIATE: la transacción toma el turno de escritura al EMPEZAR. Sin esto, dos reportes al mismo
        # tiempo podían chocar con 'database is locked'. timeout=20: espera su turno hasta 20 s en vez de fallar al instante.
        "OPTIONS": {"transaction_mode": "IMMEDIATE", "timeout": 20},
        # Base de pruebas en archivo (no en memoria) para probar escrituras simultáneas reales (RQ-16)
        "TEST": {"NAME": str(BASE_DIR / ".pruebas.sqlite3")},
    }
}

# RN-04: hash robusto (Argon2id, recomendado por OWASP). Los hash PBKDF2 antiguos se actualizan al ingresar.
# CONTRASEÑAS: se guardan encriptadas con Argon2 (el recomendado por OWASP). Nunca en texto plano.
# ¿POR QUÉ ASÍ? Argon2 y no MD5/SHA1: Argon2 es lento a propósito y usa memoria, así que adivinar claves por fuerza
# bruta es carísimo. MD5/SHA1 se calculan millones por segundo y hoy se consideran rotos para contraseñas.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
# Reglas de contraseña: no parecida al usuario, mínimo 8 caracteres, no común (ej. '12345678'), no solo números.
# CONCEPTO · AUTH_PASSWORD_VALIDATORS: reglas que debe cumplir una contraseña nueva (largo, no común,
#   no solo números, no parecida al usuario).
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# RN-10: todo en hora de Chile, incluido el cambio de horario (zoneinfo + tzdata)
# Idioma español de Chile y zona horaria de Santiago (con cambio de horario).
# ¿POR QUÉ ASÍ? es-cl y hora de Chile: los usuarios son de una empresa chilena; fechas dd-mm-aaaa, miles con punto
# y la jornada de trabajo se corta a la hora local, no en UTC.
LANGUAGE_CODE = "es-cl"
TIME_ZONE = "America/Santiago"  # Zona horaria de Chile
USE_I18N = True  # Traducciones activadas
USE_TZ = True  # Fechas guardadas con zona horaria (evita errores en cambio de horario)
USE_THOUSAND_SEPARATOR = True  # Miles con punto en las plantillas

# Archivos estáticos (CSS, JS).
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"  # Carpeta donde se juntan los archivos estáticos para producción

# RN-06: archivos subidos fuera de la carpeta pública. Solo se entregan con un enlace firmado que vence.
# Archivos subidos (fotos, documentos) en media/. NO son públicos: solo se abren con enlace firmado.
MEDIA_ROOT = Path(env("MEDIA_RUTA", str(BASE_DIR / "media")))
MEDIA_URL = "/no-publico/"  # Ruta inexistente a propósito: los archivos solo se entregan por el Proxy (archivo_privado)
# Los enlaces a archivos vencen en 600 s = 10 minutos.
# ¿POR QUÉ ASÍ? 10 minutos: alcanza para abrir la foto o el PDF, y si alguien copia el enlace y lo reenvía, deja de
# servir pronto. Un enlace permanente (/media/foto.jpg) lo podría abrir cualquiera que lo consiga.
ARCHIVO_ENLACE_SEGUNDOS = int(env("ARCHIVO_ENLACE_SEGUNDOS", "600"))  # el enlace vence en 10 minutos
# Límites de tamaño de lo que se sube.
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
# Tope del formulario SIN contar archivos (los archivos tienen su propio límite en forms.py)
DATA_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024

# Sesión y acceso
# A dónde va el usuario: login si no tiene sesión, panel al entrar, login al salir.
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "panel"  # Tras iniciar sesión, al panel
LOGOUT_REDIRECT_URL = "login"  # Tras cerrar sesión, al login

# RN-04: la sesión se cierra tras N minutos sin actividad (cada solicitud renueva el plazo)
# La sesión dura 30 minutos SIN ACTIVIDAD...
# ¿POR QUÉ ASÍ? 30 minutos de inactividad: los equipos se usan en faena y en computadores compartidos; si alguien se
# va sin cerrar sesión, se cierra sola. Más corto molestaría al operador a mitad de un reporte.
SESSION_COOKIE_AGE = int(env("SESION_INACTIVIDAD_MINUTOS", "30")) * 60
# ...cada página que abre renueva el plazo...
SESSION_SAVE_EVERY_REQUEST = True
# ...se cierra al cerrar el navegador...
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
# ...y JavaScript no puede leer la cookie de sesión (protege contra robo de sesión).
SESSION_COOKIE_HTTPONLY = True

# Bloqueo tras 5 intentos fallidos, por 10 minutos (lo aplica LoginView en views.py).
LOGIN_MAX_INTENTOS = 5
# ¿POR QUÉ ASÍ? 5 intentos y 10 minutos: frena a quien prueba claves al azar, pero un usuario que se equivoca solo
# espera unos minutos (no queda bloqueado para siempre ni tiene que llamar a soporte).
LOGIN_BLOQUEO_MINUTOS = 10

# El enlace para recuperar la contraseña vence en 1 hora.
PASSWORD_RESET_TIMEOUT = 60 * 60  # RQ-02: el enlace de recuperación vence en 1 hora y sirve una sola vez

# No se puede mostrar el sistema dentro de un marco de otra página.
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True  # El navegador no 'adivina' el tipo de archivo
# SOLO EN PRODUCCIÓN: cookies solo por HTTPS, redirigir a HTTPS y HSTS (el navegador recuerda usar siempre HTTPS).
if not DEBUG and not PRUEBAS:
    SESSION_COOKIE_SECURE = True  # Cookie de sesión solo por HTTPS
    CSRF_COOKIE_SECURE = True  # Cookie CSRF solo por HTTPS
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SSL_REDIRECT", True)  # Redirige http -> https
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")  # Reconoce HTTPS detrás de un proxy
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30  # HSTS: el navegador recuerda por 30 días que debe usar HTTPS
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True  # También para subdominios
    SECURE_REFERRER_POLICY = "same-origin"  # No filtra la URL completa a otros sitios

# Reglas del negocio configurables
# Reglas del negocio que se pueden cambiar sin tocar el código: hora de corte (20:00) y días de aviso de documentos (30).
HORA_CORTE = env("HORA_CORTE", "20:00")       # RQ-18: hora de corte del reporte de entrega (hora de Chile)
DIAS_AVISO_DOCUMENTO = int(env("DIAS_AVISO_DOCUMENTO", "30"))  # RQ-12

# Correo (RQ-23). En el avance se usa un buzón de pruebas local (Mailpit en localhost:1025, web en :8025).
# Correo: remitente, prefijo del asunto y servidor (en la demo, Mailpit en el puerto 1025).
DEFAULT_FROM_EMAIL = env("CORREO_REMITENTE", "SIGA EMSE <notificaciones@siga-emse.test>")
EMAIL_SUBJECT_PREFIX = "[SIGA EMSE] "  # Prefijo del asunto de los correos
# Configuración de cada remitente de correo
MAILERS = {
    "default": {
        "BACKEND": env("EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend"),
        "OPTIONS": {
            k: v for k, v in {
                "host": env("EMAIL_HOST", "localhost"),
                "port": int(env("EMAIL_PORT", "1025")),
                "username": env("EMAIL_HOST_USER"),
                "password": env("EMAIL_HOST_PASSWORD"),
                "use_tls": env_bool("EMAIL_USE_TLS", False),
                "timeout": 10,
            }.items()
        } if "smtp" in env("EMAIL_BACKEND", "smtp") else {},
    },
}

# Tipo de id automático de las tablas.
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Los mensajes del sistema (por ejemplo, errores del correo) se muestran en la terminal.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"consola": {"class": "logging.StreamHandler"}},
    "loggers": {"core": {"handlers": ["consola"], "level": "INFO"}},
}

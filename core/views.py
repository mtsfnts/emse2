"""Capa de CONTROL: recibe cada petición, verifica sesión y permiso, y delega en formularios, servicios y modelos.

Ingeniería de Software:
- Controlador (GRASP): cada función de vista atiende un evento del usuario y no contiene reglas de negocio;
  esas viven en servicios.py y models.py.
- Decorator (GoF): @login_required, @permission_required y solo_roles() agregan control de acceso a una vista
  sin modificarla. Ocultar un botón no es seguridad: el servidor responde 403 aunque se escriba la URL.
- Proxy de protección (GoF): archivo_privado() se interpone entre el usuario y el archivo real; verifica el
  enlace firmado (core/archivos.py) y el permiso sobre el equipo antes de entregarlo.
- Observer (GoF): reporte_entrega() emite la señal lectura_registrada; el aviso de umbral lo decide el receptor
  en core/signals.py, no la vista.
- Template Method (GoF): LoginView hereda el flujo de inicio de sesión de Django y solo redefine post() y
  form_invalid() para bloquear la cuenta tras 5 intentos fallidos.
"""
# --- Importaciones: herramientas de Python y de Django que usa este archivo ---
import csv
import mimetypes  # Para saber el tipo de un archivo (pdf, jpg) al entregarlo
import uuid  # Genera códigos únicos (uuid) para cada envío
from datetime import timedelta  # Diferencias de tiempo (días, semanas)
from functools import reduce, wraps  # reduce: combinar una lista; wraps: conserva el nombre de la vista decorada
from operator import or_  # or_ = el operador | (para unir condiciones)
from pathlib import Path  # Rutas de archivos

from django.conf import settings  # Configuración del proyecto
from django.contrib import messages  # Mensajes de colores (verde, amarillo, rojo) que se muestran tras una acción
from django.contrib.auth import views as auth_views  # Vistas de login y contraseña de Django
# Decoradores: exigir sesión iniciada y exigir un permiso
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.models import User  # Tabla de cuentas
from django.core import signing  # Firma de enlaces
from django.core.cache import cache  # Caché: guarda los intentos fallidos de login
from django.core.exceptions import PermissionDenied, ValidationError  # 403 (sin permiso) y error de validación
from django.core.paginator import Paginator  # Divide listas largas en páginas
from django.db import IntegrityError, transaction  # IntegrityError: la base rechazó un duplicado; transaction: todo o nada
# Herramientas para consultas: condiciones, sumas, conteos
from django.db.models import Case, Count, Exists, ExpressionWrapper, F, IntegerField, OuterRef, Q, Sum, Value, When
from django.http import FileResponse, Http404, HttpResponse, JsonResponse  # Tipos de respuesta: archivo, 404, HTML, JSON
# Atajos: buscar o dar 404, redirigir, mostrar una plantilla
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy  # URL a partir del nombre de la ruta
from django.utils import timezone  # Fecha y hora de Chile
from django.utils.html import format_html  # Arma HTML escapando los datos (evita XSS)
from django.utils.http import url_has_allowed_host_and_scheme  # Revisa que un destino sea de este sitio
from django.views.decorators.http import require_http_methods, require_POST  # Solo permite ciertos métodos (GET/POST)

# Nuestros propios archivos: reglas del negocio (servicios), enlaces firmados (archivos), señal del Observer (signals).
from . import servicios
from . import catalogo_vehiculos  # v2.3: marcas y modelos para el desplegable dependiente
from .archivos import verificar  # Revisa enlaces firmados (Proxy)
from .notificaciones import notificar  # v2.3: crea el aviso escrito por un usuario (y su correo)
from .signals import lectura_registrada  # Señal del Observer
# Formularios que validan lo que escribe el usuario (forms.py).
from .forms import (
    ActivoForm, AprobacionForm, AsignacionForm, AuditoriaFiltroForm, ContratoForm, TipoDocumentoForm, TipoEquipoForm, ConsultaFlotaForm, CrearOTPreventivaForm, CuentaForm, DocumentoForm,
    AvisoManualForm, EvidenciasForm, ItemFormSet, LoginForm, MAX_FOTOS, MiCorreoForm, OrdenTrabajoForm, ReporteEntregaForm,
    RevisionDocumentoForm, SuspenderAsignacionForm,
)
# Tablas de la base de datos y funciones de ayuda (models.py).
from .models import (
    CATEGORIAS_COSTO, TASA_COSTO_VARIABLE, Activo, AprobacionCosto, Asignacion, Contrato, DocumentoEquipo,
    EvidenciaOT, FotoLectura, ItemOT, Lectura, OrdenTrabajo, RegistroAuditoria, RevisionDocumento, TipoDocumento,
    TipoEquipo, activos_visibles, auditar, contratos_de, rol_de,
)


# DECORADOR PROPIO 'solo_roles': se pone encima de una vista como @solo_roles("Administrador").
# Funciona como un guardia en la puerta: si el rol del usuario no está en la lista, responde 403 (acceso denegado).
# ¿POR QUÉ ASÍ? Patrón Decorator: el control de rol se escribe una vez y se 'pega' sobre cada vista con @solo_roles.
# Alternativa descartada: un 'if rol != ...' al inicio de cada vista, fácil de olvidar en una vista nueva.
# CONCEPTO · Decorador: una función que 'envuelve' a otra para agregarle algo antes de ejecutarla.
#   Se escribe con @ encima de la vista. Aquí revisa el rol; si no corresponde, responde 403 sin ejecutar la vista.
def solo_roles(*roles):
    """Restringe una vista a ciertos roles; el servidor responde 403 aunque se escriba la URL."""
    # 'decorador' recibe la vista que se quiere proteger.
    # ¿POR QUÉ ASÍ? Se usa una función dentro de otra (closure) para que solo_roles reciba los roles UNA vez
    # ('Administrador', 'HSEQ'...) y luego pueda envolver cualquier vista con esa lista ya guardada.
    # Alternativa descartada: una clase Mixin por rol; obligaría a convertir todas las vistas de función en clases.
    def decorador(vista):
        # 'envoltura' se ejecuta ANTES de la vista real, en cada petición.
        # ¿POR QUÉ ASÍ? @wraps(vista) copia el nombre y la documentación de la vista original en la envoltura: así los
        # mensajes de error, la auditoría y las pruebas siguen mostrando 'usuarios' y no 'envoltura'. Se aplica
        # login_required POR FUERA para que un visitante sin sesión vaya al login (302) y no reciba un 403 confuso.
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            # rol_de() (models.py) devuelve el rol del usuario: Administrador, HSEQ, Mantenimiento, Bodega u Operador.
            if rol_de(request.user) not in roles:
                # Rol no permitido: se corta aquí y Django muestra la página 403.
                # CONCEPTO · raise PermissionDenied: corta la vista y responde 403 'acceso denegado'.
                raise PermissionDenied
            # Rol permitido: recién ahora se ejecuta la vista real.
            return vista(request, *args, **kwargs)
        # login_required además obliga a tener la sesión iniciada (si no, manda al login).
        return login_required(envoltura)
    return decorador  # Devuelve el decorador listo


# Formatea un número con punto de miles al estilo chileno: 9500 -> '9.500'.
# ¿POR QUÉ ASÍ? Se formatea a mano con f-string + replace porque es una sola línea, no depende del idioma del servidor
# y siempre da el formato chileno (9.500).
# Alternativa descartada: locale.setlocale('es_CL'); depende de que el sistema operativo tenga instalado ese idioma
# (en Windows y en GitHub Actions no siempre está) y cambia el formato de TODO el proceso.
def _miles(n):
    return f"{n:,}".replace(",", ".")  # 9620 -> '9.620'


# ---------------------------------------------------------------------------
# Acceso (RQ-01, RQ-02, RN-04)
# ---------------------------------------------------------------------------
# Inicio de sesión. HEREDA la pantalla de login que ya trae Django (patrón Template Method)
# y solo cambia lo necesario: bloquear la cuenta tras 5 intentos fallidos.
# ¿POR QUÉ ASÍ? Se HEREDA del LoginView de Django (patrón Template Method) y solo se cambia lo necesario (bloqueo
# por intentos). Escribir el login desde cero arriesga errores de seguridad que Django ya resolvió.
# CONCEPTO · Vista basada en clase: Django trae vistas listas (login, cambio de clave) y se heredan
#   con class Mi(VistaDeDjango). Solo se reescriben los métodos que se quieren cambiar (form_valid, form_invalid).
class LoginView(auth_views.LoginView):
    # HTML que se muestra.
    template_name = "registration/login.html"
    # Formulario de login (forms.py).
    authentication_form = LoginForm
    # Si ya inició sesión y entra a /login/, lo manda directo al panel.
    redirect_authenticated_user = True

    # Nombre con que se guarda el contador de intentos fallidos de ESE usuario (en la caché, memoria temporal).
    # ¿POR QUÉ ASÍ? El contador es por usuario + IP: así un tercero no puede bloquear la cuenta de otra persona
    # desde su computador. Costo aceptado: quien cambia de IP puede seguir probando claves; lo frenan la clave
    # robusta exigida (8+ caracteres, no común) y Argon2. En producción se sumaría un límite en el servidor web.
    def _clave(self):
        # v2.2: se cuenta por usuario + dirección IP. Así, alguien desde otro equipo no puede bloquear
        # a propósito la cuenta de otra persona escribiendo mal su clave 5 veces.
        ip = self.request.META.get("REMOTE_ADDR", "")
        # Clave por usuario + IP (otro computador no bloquea su cuenta)
        return f"login-fallidos-{self.request.POST.get('username', '').strip().lower()}-{ip}"

    # Se ejecuta cuando el usuario aprieta 'Ingresar'.
    # ¿POR QUÉ ASÍ? Se revisa el bloqueo en post() ANTES de llamar a Django: así, estando bloqueado, ni siquiera se
    # compara la contraseña (no se le da al atacante la posibilidad de seguir probando).
    # Alternativa descartada: un paquete externo como django-axes; agrega dependencias y tablas para algo que se
    # resuelve en pocas líneas con la caché.
    def post(self, request, *args, **kwargs):
        # ¿Ya lleva 5 o más intentos fallidos? (LOGIN_MAX_INTENTOS está en settings.py)
        if cache.get(self._clave(), 0) >= settings.LOGIN_MAX_INTENTOS:
            # Entonces muestra el mensaje de cuenta bloqueada y no deja ni intentar.
            # CONCEPTO · messages: mensajes de un solo uso que se muestran en la próxima página (verde=success,
            #   rojo=error, amarillo=warning, azul=info). Sobreviven al redirect porque se guardan en la sesión.
            messages.error(
                request,
                f"Cuenta bloqueada temporalmente por intentos fallidos. "
                f"Intente nuevamente en {settings.LOGIN_BLOQUEO_MINUTOS} minutos.",
            )
            return redirect("login")  # Vuelve al login
        # Si no está bloqueado, sigue el login normal de Django.
        return super().post(request, *args, **kwargs)

    # Se ejecuta cuando la contraseña es incorrecta.
    # ¿POR QUÉ ASÍ? form_invalid es el 'gancho' que Django llama cuando la clave es incorrecta (Template Method): se
    # suma el fallo ahí y no se repite la lógica de autenticación. El tiempo de vida del contador (timeout de la
    # caché) hace de 'desbloqueo automático' sin necesitar una tarea programada.
    def form_invalid(self, form):
        clave = self._clave()  # Clave de los intentos
        # Suma 1 al contador de fallos; el contador se borra solo después de LOGIN_BLOQUEO_MINUTOS (10 min).
        cache.set(clave, cache.get(clave, 0) + 1, settings.LOGIN_BLOQUEO_MINUTOS * 60)
        return super().form_invalid(form)  # Muestra el login con el error

    # Se ejecuta cuando el login es correcto.
    # ¿POR QUÉ ASÍ? Al entrar bien se borra el contador: un usuario que se equivocó 3 veces y luego acertó no debe
    # quedar 'a 2 intentos' del bloqueo para siempre.
    def form_valid(self, form):
        # Borra el contador de fallos: parte de cero.
        cache.delete(self._clave())
        return super().form_valid(form)  # Inicia sesión normalmente


# Recuperar contraseña: hereda la vista de Django y solo indica qué HTML y qué correo usar.
# ¿POR QUÉ ASÍ? Se hereda PasswordResetView de Django porque ya genera un token de un solo uso que vence
# (PASSWORD_RESET_TIMEOUT) y responde lo mismo exista o no el correo (no revela qué correos están registrados).
# Alternativa descartada: enviar una contraseña temporal por correo; viaja en texto plano y queda en la bandeja.
class RecuperarView(auth_views.PasswordResetView):
    """RQ-02: envía un enlace de un solo uso que vence (PASSWORD_RESET_TIMEOUT). No revela si el correo existe."""

    # Pantalla donde se escribe el correo.
    template_name = "registration/recuperar.html"
    # Correo en texto plano, correo en HTML y asunto del correo.
    email_template_name = "registration/correo_recuperar.txt"
    html_email_template_name = "registration/correo_recuperar.html"  # Plantilla HTML del correo de recuperación
    subject_template_name = "registration/correo_recuperar_asunto.txt"  # Asunto del correo
    # A dónde ir después de enviar.
    success_url = reverse_lazy("recuperar_enviado")
    # Dirección del sitio para armar el enlace del correo.
    extra_email_context = {"site_url": settings.SITE_URL}

    # Antes de enviar, quita espacios sobrantes al correo escrito.
    # ¿POR QUÉ ASÍ? Se limpian los espacios antes de buscar el correo: al copiar y pegar desde el celular suele quedar
    # un espacio al final y la búsqueda fallaría sin que el usuario entienda por qué.
    def form_valid(self, form):
        # CONCEPTO · cleaned_data: diccionario con los datos YA validados y convertidos (texto -> número, texto -> fecha).
        #   Nunca se usa request.POST directo para guardar: ahí los datos vienen sin revisar.
        form.cleaned_data["email"] = form.cleaned_data["email"].strip()  # Correo sin espacios
        return super().form_valid(form)  # Sigue el proceso de Django


# Página del enlace que llega por correo: aquí se escribe la contraseña nueva.
# ¿POR QUÉ ASÍ? Solo se indica la plantilla y el destino: la validación del token, que la clave sea robusta
# (AUTH_PASSWORD_VALIDATORS) y el guardado con hash Argon2 ya los hace Django. Reescribirlo no aporta y agrega riesgo.
class RecuperarConfirmarView(auth_views.PasswordResetConfirmView):
    template_name = "registration/recuperar_confirmar.html"  # Plantilla de la nueva contraseña
    success_url = reverse_lazy("recuperar_listo")  # A dónde va al terminar


# Cambiar contraseña con la sesión iniciada (vista de Django).
# ¿POR QUÉ ASÍ? Se reutiliza PasswordChangeView: pide la clave actual (evita que alguien con el computador
# desbloqueado cambie la clave) y mantiene la sesión abierta tras el cambio (update_session_auth_hash).
class CambiarClaveView(auth_views.PasswordChangeView):
    template_name = "core/cambiar_clave.html"  # Plantilla
    success_url = reverse_lazy("mi_cuenta")  # A dónde va al terminar

    # Después de cambiarla, muestra el mensaje verde. El correo de aviso lo envía signals.py (Observer).
    # ¿POR QUÉ ASÍ? El mensaje verde va aquí, pero el correo de aviso NO: lo envía signals.py (Observer). Así el aviso
    # se envía también si la clave se cambia desde otro lugar (admin, recuperación), sin duplicar código.
    def form_valid(self, form):
        respuesta = super().form_valid(form)  # Cambia la clave (Django)
        messages.success(self.request, "Su contraseña se cambió. Le enviamos un aviso a su correo.")  # Mensaje verde
        return respuesta  # Sigue a la página de éxito


# Mi cuenta: el usuario cambia su correo.
# Solo usuarios con sesión iniciada.
# CONCEPTO · Vista basada en función: recibe 'request' (la petición: quién es el usuario, qué envió, si es GET o POST)
#   y devuelve una respuesta: render() = mostrar una plantilla HTML; redirect() = mandar al navegador a otra URL.
# ¿POR QUÉ ASÍ? El usuario solo puede cambiar su CORREO, no su nombre, RUT ni rol: esos datos los controla el
# Administrador. Por eso MiCorreoForm tiene un único campo. Se usa una vista de función (no clase) porque es corta y
# se lee de arriba abajo en la defensa. Tras guardar se redirige (Post/Redirect/Get) para que recargar la página no
# repita el cambio.
@login_required
def mi_cuenta(request):
    # Formulario con los datos actuales del usuario (si viene un POST, con lo que escribió).
    form = MiCorreoForm(request.POST or None, instance=request.user)
    # Si apretó Guardar y el correo es válido...
    # CONCEPTO · GET = pedir/ver una página. POST = enviar un formulario (guardar algo).
    #   Por eso las vistas preguntan request.method: con GET muestran el formulario y con POST lo procesan.
    # CONCEPTO · form.is_valid(): ejecuta TODAS las validaciones del formulario (tipos, obligatorios, clean_*, clean).
    #   Si algo falla, devuelve False y los errores quedan en form.errors para mostrarlos junto a cada campo.
    if request.method == "POST" and form.is_valid():
        # ...se guarda en la base de datos,
        form.save()
        # ...queda registrado en la auditoría,
        auditar(request.user, "Cambiar correo", request.user)
        # ...y se muestra el mensaje verde.
        messages.success(request, "Su correo se actualizó. Avisamos a la dirección nueva y a la anterior.")
        return redirect("mi_cuenta")  # Vuelve a Mi cuenta (patrón PRG)
    # Si es la primera vez que entra (GET) o hubo error: muestra la página con el formulario.
    return render(request, "core/mi_cuenta.html", {"form": form})


# v2.3: RESUMEN DE FLOTA (los cuadros de arriba en Equipos y en los paneles): total, disponibles, asignados hoy, en
# mantención, detenidos y bloqueados. Recibe la lista de equipos YA filtrada (por tipo, búsqueda o permisos), así los
# cuadros siempre muestran lo mismo que la lista de abajo: si se elige «Camioneta», cuentan solo camionetas.
# ¿POR QUÉ ASÍ? Una sola consulta con aggregate(Count(filter=...)): la base cuenta todo de una vez, igual que el resto de
# los indicadores (optimización v1.1). 'Asignados' se calcula con Exists (¿tiene una asignación vigente que incluya
# hoy?) porque no es un estado del equipo: un equipo asignado también puede estar disponible o en mantención.
# Los dados de baja no cuentan en la flota (ya no se usan).
# Alternativa descartada: un contador por cada cuadro (6 consultas) o recorrer los equipos en Python.
def resumen_flota(qs):
    hoy = timezone.localdate()  # Hoy en Chile
    vigente_hoy = Asignacion.objects.filter(activo=OuterRef("pk"), estado="vigente", desde__lte=hoy, hasta__gte=hoy)
    return qs.exclude(estado="baja").annotate(asignado_hoy=Exists(vigente_hoy)).aggregate(
        total=Count("id"),
        disponibles=Count("id", filter=Q(estado="disponible")),
        asignados=Count("id", filter=Q(asignado_hoy=True)),
        mantencion=Count("id", filter=Q(estado="mantencion")),
        detenidos=Count("id", filter=Q(estado="detenido")),
        bloqueados=Count("id", filter=Q(estado="bloqueado")),
    )


# v2.3: tipo de equipo elegido en el selector de los cuadros (?tipo=3), o None si es «Todos».
# ¿POR QUÉ ASÍ? Se acepta solo un número que exista en la tabla de tipos: un valor inventado en la dirección se ignora
# (muestra toda la flota) en vez de dar un error.
def _tipo_elegido(request):
    tipo = request.GET.get("tipo", "")
    return TipoEquipo.objects.filter(pk=int(tipo)).first() if tipo.isdigit() else None


# v2.3: datos para el bloque de cuadros de los paneles (selector de tipo + resumen de ese tipo).
# ¿POR QUÉ ASÍ? Los paneles de Administrador y Mantenimiento usan el mismo bloque: se arma en una función para que ambos
# cuenten igual. Solo se ofrecen en el selector los tipos que tienen equipos (no tiene sentido elegir un tipo vacío).
def _contexto_resumen(request):
    tipo = _tipo_elegido(request)  # Tipo elegido (o None = toda la flota)
    qs = Activo.objects.all() if tipo is None else Activo.objects.filter(tipo=tipo)
    return {
        "resumen": resumen_flota(qs), "tipo_resumen": tipo,
        "tipos_resumen": TipoEquipo.objects.filter(activos__isnull=False).distinct(),  # Solo tipos con equipos
    }


# ---------------------------------------------------------------------------
# Paneles por rol (RQ-03)
# ---------------------------------------------------------------------------
# Calcula los números del panel: cuántos equipos disponibles, en mantención, detenidos, bloqueados, etc.
# ¿POR QUÉ ASÍ? Los conteos se hacen con aggregate + Count(filter=Q(...)): la base de datos devuelve todos los números
# en UNA consulta. Esta optimización bajó el p95 del panel de 7,8 s a 1,3 s en la v1.1.
# Alternativa descartada: recorrer los equipos en Python y contar con if; trae todas las filas a memoria y es lento.
# Es una función aparte porque la usan dos paneles (Mantenimiento y Administrador): se escribe una vez.
def _indicadores_flota():
    # Todos los equipos menos los dados de baja.
    activos = Activo.objects.exclude(estado="baja")
    # aggregate + Count = la base de datos cuenta en UNA sola consulta (más rápido que contar en Python).
    conteo = activos.aggregate(
        total=Count("id"),
        disponibles=Count("id", filter=Q(estado="disponible")),
        mantencion=Count("id", filter=Q(estado="mantencion")),
        detenidos=Count("id", filter=Q(estado="detenido")),
        bloqueados=Count("id", filter=Q(estado="bloqueado")),
    )
    # Cuántas OT preventivas se emitieron y cuántas se cerraron (para el % de cumplimiento).
    prev = OrdenTrabajo.objects.filter(tipo="preventiva").aggregate(
        emitidas=Count("id"), cerradas=Count("id", filter=Q(estado="cerrada"))
    )
    # Equipos que pasaron su umbral de aviso (con_aviso está en models.py, patrón Repository).
    alertas = activos.con_aviso().con_ot_preventiva_abierta()
    # Devuelve un diccionario con los números que muestra el HTML del panel.
    return {
        "kpi_disponibles": conteo["disponibles"],
        "kpi_mantencion": conteo["mantencion"],
        "kpi_detenidos": conteo["detenidos"],
        "kpi_bloqueados": conteo["bloqueados"],
        "kpi_alertas": alertas.count(),
        # Solo las 8 primeras alertas para no llenar la pantalla.
        "alertas": alertas[:8],
        # Porcentaje de equipos disponibles ('or 1' evita dividir por cero si no hay equipos).
        "pct_disponibilidad": round(100 * conteo["disponibles"] / (conteo["total"] or 1)),
        # Porcentaje de preventivas cerradas; si no hay ninguna emitida, 0.
        "pct_cumplimiento": round(100 * prev["cerradas"] / prev["emitidas"]) if prev["emitidas"] else 0,
    }


# Avisos NO leídos del usuario (máximo 6) para mostrarlos en el panel.
# ¿POR QUÉ ASÍ? Se limita a 6 y solo NO leídos: el panel es un resumen; la lista completa está en la página de avisos.
# Los avisos se leen desde la relación request.user.avisos, así nadie puede ver avisos de otra persona.
def _avisos(request, n=6):
    return request.user.avisos.filter(leido=False)[:n]  # Últimos avisos sin leer


# Panel del OPERADOR: solo sus equipos y sus reportes. Nunca ve costos.
# ¿POR QUÉ ASÍ? Cada rol tiene su propia función de panel (en vez de un único panel lleno de 'if'): cada una arma solo
# los datos que ese rol necesita y es más fácil de probar y explicar. El operador usa activos_visibles(): solo ve los
# equipos de sus contratos, y ningún dato de costos (RN-05).
def _panel_operador(request):
    """Lo que necesita quien entrega el equipo al final de la jornada (sin costos)."""
    # Lecturas que hizo este usuario.
    # CONCEPTO · select_related / prefetch_related: traen en la MISMA consulta los datos relacionados (equipo, tipo...).
    #   Sin esto, mostrar 100 OT haría 100 consultas extra a la base (problema 'N+1').
    mis_lecturas = Lectura.objects.filter(autor=request.user).select_related("activo")
    # activos_visibles: solo los equipos asignados a sus contratos (models.py).
    equipos = activos_visibles(request.user).exclude(estado="baja").select_related("contrato")
    # Fecha de hoy en hora de Chile.
    hoy = timezone.localdate()
    # Datos que se envían al HTML del panel del operador.
    return {
        "contratos": contratos_de(request.user),
        "ultimos_reportes": mis_lecturas[:6],
        # Cuántos reportes hizo hoy.
        "reportes_hoy": mis_lecturas.filter(fecha__date=hoy).count(),
        # Sus reportes con falla u observación, con la OT que se generó.
        "mis_fallas": mis_lecturas.exclude(condicion="operativo").prefetch_related("ordenes_generadas")[:6],
        "equipos": equipos[:12],
        "total_equipos": equipos.count(),
        # Hora límite del reporte de entrega (20:00 por defecto).
        "corte": settings.HORA_CORTE,
    }


# Panel de MANTENIMIENTO: indicadores de flota + sus OT + reportes por revisar.
# ¿POR QUÉ ASÍ? Mantenimiento reutiliza _indicadores_flota() y le agrega lo suyo (sus OT, OT sin responsable, reportes
# con falla). Los reportes 'por revisar' se filtran con Q(...) | Q(...) para traer en UNA consulta los que tienen
# falla u observación en el checklist.
def _panel_mantenimiento(request):
    # Parte de los indicadores generales.
    ctx = _indicadores_flota()
    ctx.update(_contexto_resumen(request))  # v2.3: cuadros de resumen de flota (con selector de tipo)
    # OT que no están cerradas.
    abiertas = OrdenTrabajo.objects.abiertas().select_related("activo", "responsable")
    # Agrega los datos del panel
    ctx.update({
        # Las OT donde él es responsable.
        "mis_ot": abiertas.filter(responsable=request.user)[:8],
        "kpi_mis_ot": abiertas.filter(responsable=request.user).count(),
        # OT abiertas que nadie ha tomado.
        "ot_sin_responsable": abiertas.filter(responsable__isnull=True)[:6],
        # Reportes con falla u observación para que Mantenimiento los revise.
        "reportes_revisar": (Lectura.objects
                             .filter(Q(condicion__in=["observaciones", "falla"]) | Q(checklist__icontains="observado"))
                             .select_related("activo", "autor")[:8]),
    })
    # Devuelve todos los datos al HTML.
    return ctx


# Panel de BODEGA: ítems de OT pendientes (solicitados, recibidos, sin costo real).
# ¿POR QUÉ ASÍ? Bodega ve ítems (repuestos y servicios), no OT completas: su trabajo es pedir, recibir y registrar el
# costo real. Se excluyen las OT cerradas porque esos ítems ya no se pueden modificar. con_costos() (QuerySet propio)
# calcula los totales en la base de datos en vez de hacerlo fila por fila.
def _panel_bodega(request):
    # Ítems de OT que no están cerradas. select_related trae el equipo en la misma consulta (más rápido).
    pendientes = ItemOT.objects.exclude(orden__estado="cerrada").select_related("orden__activo")
    # Datos del panel de bodega
    return {
        # Repuestos pedidos que no han llegado.
        "solicitados": pendientes.filter(estado="solicitado")[:10],
        "recibidos": pendientes.filter(estado="recibido")[:8],
        # Ítems a los que bodega todavía no les registra el costo real.
        "sin_costo": pendientes.filter(costo_real__isnull=True)[:8],
        "kpi_solicitados": pendientes.filter(estado="solicitado").count(),
        "kpi_recibidos": pendientes.filter(estado="recibido").count(),
        "kpi_sin_costo": pendientes.filter(costo_real__isnull=True).count(),
        # OT detenidas esperando repuesto, con sus costos calculados.
        "ot_espera": OrdenTrabajo.objects.filter(estado="espera").select_related("activo", "responsable").con_costos(),
    }


# Panel de HSEQ: documentos de los equipos (por revisar, por vencer, vencidos) y equipos bloqueados.
# ¿POR QUÉ ASÍ? El panel de HSEQ se organiza por URGENCIA (pendientes, por vencer en 30 días, vencidos, observados)
# porque un documento vencido bloquea el equipo. Los 30 días salen de settings.DIAS_AVISO_DOCUMENTO para poder
# ajustarlos sin tocar el código.
def _panel_hseq(request):
    hoy = timezone.localdate()  # Hoy
    # Fecha límite para el aviso: hoy + 30 días (DIAS_AVISO_DOCUMENTO en settings.py).
    limite = hoy + timedelta(days=settings.DIAS_AVISO_DOCUMENTO)
    docs = DocumentoEquipo.objects.select_related("activo", "tipo")  # Documentos con su equipo y tipo (una sola consulta)
    # Datos del panel de HSEQ
    return {
        # Documentos subidos que HSEQ aún no revisa.
        "pendientes": docs.filter(estado="pendiente")[:20],
        # Aprobados que vencen dentro de los próximos 30 días, ordenados por el que vence primero.
        "por_vencer": docs.filter(estado="aprobado", fecha_vencimiento__gte=hoy, fecha_vencimiento__lte=limite).order_by("fecha_vencimiento")[:20],
        # Aprobados que ya vencieron.
        "vencidos": docs.filter(estado="aprobado", fecha_vencimiento__lt=hoy).order_by("fecha_vencimiento")[:20],
        # Documentos que HSEQ observó o rechazó.
        "observados": docs.filter(estado__in=["observado", "rechazado"])[:20],
        # Equipos bloqueados por documentación.
        "bloqueados": Activo.objects.filter(estado="bloqueado"),
        "kpi_pendientes": docs.filter(estado="pendiente").count(),
        "kpi_por_vencer": docs.filter(estado="aprobado", fecha_vencimiento__gte=hoy, fecha_vencimiento__lte=limite).count(),
        "kpi_bloqueados": Activo.objects.filter(estado="bloqueado").count(),
        "dias_aviso": settings.DIAS_AVISO_DOCUMENTO,
    }


# Panel del ADMINISTRADOR: indicadores de flota + costos por contrato y categoría + aprobaciones pendientes.
# ¿POR QUÉ ASÍ? Solo se suman costos REALES (costo_real no nulo): sumar costos previstos como si fueran gastos
# inflaría o desinflaría el informe. El T5 (12 %) se calcula aquí a partir de T1-T4 con la constante
# TASA_COSTO_VARIABLE, la misma que usa la OT, para que el panel y la hoja de vida den siempre el mismo número.
def _panel_administrador(request):
    ctx = _indicadores_flota()  # Indicadores generales
    ctx.update(_contexto_resumen(request))  # v2.3: cuadros de resumen de flota (con selector de tipo)
    # Solo los ítems que ya tienen costo real (para no sumar estimaciones como si fueran gastos).
    reales = ItemOT.objects.filter(costo_real__isnull=False)
    # Total gastado por contrato, de mayor a menor.
    por_contrato = (reales.values("orden__contrato__denominacion")
                    .annotate(total=Sum("costo_real"), ot=Count("orden", distinct=True)).order_by("-total"))
    # Total por categoría de costo (T1 a T4).
    por_cat = {r["categoria"]: r["t"] for r in reales.values("categoria").annotate(t=Sum("costo_real"))}
    # Arma la lista T1..T4 en orden; si una categoría no tiene gastos, pone 0.
    desglose = [(nombre, por_cat.get(clave) or 0) for clave, nombre in CATEGORIAS_COSTO]
    # Suma de T1 a T4.
    subtotal = sum(m for _, m in desglose)
    # T5 = 12 % de T1 a T4 (TASA_COSTO_VARIABLE en models.py).
    variable = round(subtotal * TASA_COSTO_VARIABLE)
    desglose.append(("T5 Costo variable (12 %)", variable))  # Agrega el 12 % variable
    # Fecha de hoy en hora de Chile.
    hoy = timezone.localdate()
    # Agrega los datos del panel
    ctx.update({
        "por_contrato": por_contrato[:8],
        "desglose": desglose,
        "total_mantencion": subtotal + variable,
        "pendientes_costo": ItemOT.objects.filter(costo_real__isnull=True).count(),
        "actividad": RegistroAuditoria.objects.select_related("usuario")[:12],
        # Costos que superaron el 15 % y esperan su aprobación.
        "aprobaciones": AprobacionCosto.objects.filter(estado="pendiente").select_related("orden__activo"),
        "documentos_revisados": DocumentoEquipo.objects.filter(estado__in=["observado", "rechazado"]).select_related("activo", "tipo", "revisado_por")[:8],
        # Tabla resumen: qué tiene pendiente cada rol hoy.
        "resumen_roles": [
            ("Operadores", "Reportes de entrega hoy", Lectura.objects.filter(fecha__date=hoy).count()),
            ("Mantenimiento", "OT abiertas", OrdenTrabajo.objects.abiertas().count()),
            ("Bodega", "Ítems solicitados sin recibir",
             ItemOT.objects.filter(estado="solicitado").exclude(orden__estado="cerrada").count()),
            ("HSEQ", "Documentos por revisar", DocumentoEquipo.objects.filter(estado="pendiente").count()),
        ],
        "ordenes_abiertas": OrdenTrabajo.objects.abiertas().select_related("activo", "responsable")[:8],
    })
    return ctx  # Datos del panel de administración


# Tabla que asocia cada ROL con su panel: qué HTML mostrar y qué función arma sus datos.
# Así, para agregar un rol nuevo basta con agregar una línea aquí (no un if por cada rol).
PANELES = {
    "Operador": ("core/panel_operador.html", _panel_operador),
    "Mantenimiento": ("core/panel_mantenimiento.html", _panel_mantenimiento),
    "Bodega": ("core/panel_bodega.html", _panel_bodega),
    "HSEQ": ("core/panel_hseq.html", _panel_hseq),
    "Administrador": ("core/panel_administrador.html", _panel_administrador),
}


# PANEL PRINCIPAL (dirección raíz): cada rol ve un panel distinto.
# Hay que tener sesión iniciada.
# ¿POR QUÉ ASÍ? Un solo /panel/ que muestra un tablero distinto según el rol, y no 5 URLs: cada persona entra siempre
# al mismo lugar y ve solo lo suyo (el operador no ve costos, bodega no ve aprobaciones).
@login_required
def panel(request):
    # ¿Qué rol tiene el usuario?
    rol = rol_de(request.user)
    # Busca en PANELES qué HTML y qué función le corresponden.
    plantilla, construir = PANELES[rol]
    # Arma los datos de ese panel.
    contexto = construir(request)
    # Agrega el rol y los avisos no leídos.
    contexto.update({"rol": rol, "avisos": _avisos(request)})
    # render = junta el HTML con los datos y lo envía al navegador.
    return render(request, plantilla, contexto)


# Lista de avisos del usuario, con la pestaña «Importantes» (v2.3).
# ¿POR QUÉ ASÍ? v2.3: se quitó «Marcar todos como leídos». Marcar todo de una vez dejaba avisos 'leídos' que nadie
# abrió (ej. un documento vencido que bloquea un equipo). Ahora un aviso queda leído solo cuando se ABRE
# (abrir_aviso), así 'leído' significa que alguien realmente lo vio.
# La pestaña se elige por GET (?ver=importantes): se puede recargar y guardar como marcador, y no cambia datos.
# Se pagina de a 30 para que la página cargue rápido aunque el usuario tenga cientos de avisos.
@login_required
def avisos(request):
    # v2.3: pestañas para separar los avisos según a quién iban dirigidos (lista blanca: solo estos valores).
    # ¿POR QUÉ ASÍ? «Para mí» = escritos directamente a la persona; «Mi faena» = enviados a su contrato; «Mi rol» =
    # enviados a todo su rol; «Sistema» = los automáticos (documentos, OT, mantenciones...); «Enviados» = los que ESTA
    # persona escribió (una fila por destinatario, así ve quién ya lo leyó). Se filtra por el campo alcance que se
    # guardó al crear el aviso, no adivinando por el texto. Cualquier otro valor en la URL vuelve a «Todos».
    filtros = {"importantes": {"importante": True}, "personales": {"alcance": "persona"},
               "faena": {"alcance": "faena"}, "rol": {"alcance": "rol"}, "sistema": {"alcance": "sistema"}}
    ver = request.GET.get("ver")
    if ver == "enviados":
        lista = request.user.avisos_enviados.select_related("usuario", "contrato")  # Lo que escribió esta persona
    else:
        ver = ver if ver in filtros else "todos"
        lista = request.user.avisos.select_related("remitente", "contrato")  # Solo los avisos de ESTE usuario
        if ver in filtros:
            lista = lista.filter(**filtros[ver])
    # Muestra los avisos de a 30 por página.
    # CONCEPTO · Paginator: divide una lista larga en páginas (ej. 30 por página) para que la página cargue rápido.
    pagina = Paginator(lista, 30).get_page(request.GET.get("pagina"))
    return render(request, "core/avisos.html", {
        "avisos_lista": pagina, "pagina": pagina, "ver": ver,
        "total_importantes": request.user.avisos.filter(importante=True).count(),  # Número en la pestaña
    })


# v2.3: ESCRIBIR UN AVISO. Cualquier usuario con sesión, sin importar su rol (así lo pidió el equipo).
# ¿POR QUÉ ASÍ? Solo @login_required (no solo_roles): todos pueden avisar. Lo que SÍ cambia según el rol son los
# destinatarios posibles, y eso lo decide AvisoManualForm (el operador no puede escribir a otras faenas).
# Se reutiliza notificar() (Facade): crea un aviso por persona y le envía el correo, igual que los avisos automáticos;
# se le agregan remitente y alcance para poder separarlos en la página y en los paneles. Queda en la auditoría.
# Post/Redirect/Get: después de enviar se redirige, así recargar la página no manda el aviso dos veces.
@login_required
def crear_aviso(request):
    form = AvisoManualForm(request.POST or None, remitente=request.user)
    if request.method == "POST" and form.is_valid():
        destinatarios = form.destinatarios()
        if not destinatarios.exists():  # Ej.: una faena sin personas asignadas
            form.add_error(None, "No hay personas activas para ese destino. Elija otro.")
        else:
            d = form.cleaned_data
            nombre = request.user.get_full_name() or request.user.username
            creados = notificar(
                9, destinatarios, d["titulo"], [("De", nombre), ("Mensaje", d["texto"])],
                remitente=request.user, alcance={"persona": "persona", "faena": "faena", "rol": "rol"}[d["destino"]],
                contrato=d.get("contrato") if d["destino"] == "faena" else None,
                rol_destino=d.get("rol") if d["destino"] == "rol" else "",
            )
            para = {"persona": d.get("usuario"), "faena": d.get("contrato"), "rol": d.get("rol")}[d["destino"]]
            auditar(request.user, "Enviar aviso", f"{d['titulo']}", f"Para: {para} ({len(creados)} persona(s))")
            messages.success(request, f"Aviso enviado a {len(creados)} persona(s).")
            return redirect(reverse("avisos") + "?ver=enviados")
    return render(request, "core/aviso_form.html", {"form": form})


# v2.3: ABRIR un aviso: queda leído y se va a la página relacionada (la OT, el equipo, el documento...).
# ¿POR QUÉ ASÍ? Se envía por POST (botón «Abrir») y no con un enlace GET, porque cambia un dato (leído). Un enlace GET
# podría marcarse solo si el navegador precarga la página, y el aviso quedaría leído sin que nadie lo abriera.
# El aviso se busca DENTRO de request.user.avisos: el número de otra persona da 404 (no se puede leer ni marcar).
# Antes de redirigir se revisa que la dirección del aviso sea de este mismo sitio (evita una redirección abierta si
# alguna vez se guardara una URL externa). Si el aviso no tiene página relacionada, se vuelve a la lista.
@require_POST
@login_required
def abrir_aviso(request, pk):
    aviso = get_object_or_404(request.user.avisos, pk=pk)  # Solo avisos propios
    if not aviso.leido:  # Si no estaba leído...
        aviso.leido = True  # ...queda leído
        aviso.save(update_fields=["leido"])  # Guarda solo esa columna
    destino = aviso.url  # Página relacionada (la arma el sistema al crear el aviso)
    if destino and url_has_allowed_host_and_scheme(destino, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(destino)  # Va a la página del aviso
    messages.info(request, f"Aviso leído: {aviso.titulo}")  # Sin página relacionada: confirma y vuelve
    return redirect("avisos")


# v2.3: MARCAR o DESMARCAR un aviso como importante (el mismo botón hace las dos cosas).
# ¿POR QUÉ ASÍ? Un solo botón que alterna (como la estrella de un correo) en vez de dos botones: es más simple en el
# celular. Va por POST porque cambia datos y vuelve a la misma pestaña en que estaba el usuario (Post/Redirect/Get:
# recargar la página no repite la acción). Marcar importante NO lo deja leído: son dos cosas distintas.
@require_POST
@login_required
def marcar_importante(request, pk):
    aviso = get_object_or_404(request.user.avisos, pk=pk)  # Solo avisos propios
    aviso.importante = not aviso.importante  # Alterna: importante <-> normal
    aviso.save(update_fields=["importante"])  # Guarda solo esa columna
    if aviso.importante:
        messages.success(request, f"«{aviso.titulo}» quedó en Importantes.")  # Mensaje verde
    else:
        messages.info(request, f"«{aviso.titulo}» se quitó de Importantes.")  # Mensaje azul
    # Vuelve a la pestaña desde donde se marcó (solo 2 valores posibles: no se usa texto libre en la redirección).
    return redirect(reverse("avisos") + ("?ver=importantes" if request.POST.get("ver") == "importantes" else ""))


# BUSCADOR de la barra superior: busca un equipo por patente o nombre.
# ¿POR QUÉ ASÍ? Si la búsqueda encuentra UN solo equipo, va directo a su hoja de vida (ahorra un clic en faena).
# El buscador está arriba en todas las páginas porque la patente es lo primero que la gente conoce de un equipo.
@login_required
def buscar(request):
    # Texto que escribió el usuario, sin espacios a los lados.
    q = request.GET.get("q", "").strip()
    # Busca SOLO entre los equipos que el usuario puede ver (activos_visibles).
    # Q(...) | Q(...) = 'o': patente exacta, patente parecida o nombre parecido. El ORM protege contra inyección SQL.
    activo = activos_visibles(request.user).filter(Q(codigo__iexact=q) | Q(codigo__icontains=q) | Q(nombre__icontains=q)).first() if q else None
    # v2.2: si se envió vacío, se pide escribir algo (antes decía «No se encontró ningún equipo para «»»).
    if not q:
        messages.info(request, "Escriba una patente o el nombre de un equipo para buscar.")  # Mensaje informativo
        return redirect("panel")  # Vuelve al panel
    # Si lo encontró, abre directo su hoja de vida.
    if activo:
        return redirect("hoja_vida", pk=activo.pk)  # Va a la hoja de vida del equipo encontrado
    # Si no, mensaje azul 'No se encontró…'.
    messages.info(request, f"No se encontró ningún equipo para «{q}».")
    # Solo se vuelve a una página de este mismo sitio: evita redirigir a un sitio externo (redirección abierta)
    # Página desde donde vino el usuario (el navegador la informa en el encabezado Referer).
    origen = request.META.get("HTTP_REFERER", "")
    # Solo vuelve a esa página si es de NUESTRO sitio.
    if url_has_allowed_host_and_scheme(origen, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(origen)  # Vuelve a la página de origen
    # Si no, vuelve al panel.
    return redirect("panel")


# ---------------------------------------------------------------------------
# Consulta de flota (RQ-13, RQ-14)
# ---------------------------------------------------------------------------
# Texto que se muestra al usuario explicando cómo se ordenan los resultados de la consulta de flota.
CRITERIO_ORDEN = ("Orden de los resultados: primero los equipos disponibles; luego los que tienen más margen "
                  "antes de su próxima mantención preventiva (pueden trabajar más tiempo sin detenerse); "
                  "a igual margen, por patente o código.")


# Filtra los equipos según lo que eligió el usuario: tipo, contrato, estado y fechas.
# ¿POR QUÉ ASÍ? Es una función separada de la vista para poder probarla sola y reutilizarla en la consulta y en las
# sugerencias. Cada filtro se aplica solo si viene (consultas encadenadas de Django: no se ejecutan hasta mostrarse).
# Con fechas, se deja solo lo asignable en TODO el rango porque un equipo libre 'solo algunos días' no sirve para un
# contrato.
def filtrar_flota(base, tipo=None, contrato=None, estado="", desde=None, hasta=None):
    """Aplica todos los filtros. Con fechas, solo deja equipos asignables en todo el rango."""
    # Parte de todos los equipos que no están dados de baja.
    qs = base.exclude(estado="baja").select_related("tipo", "contrato")
    # Cada filtro se aplica solo si el usuario lo eligió.
    if tipo:
        qs = qs.filter(tipo=tipo)  # Filtra por tipo
    if contrato:  # Si se eligió contrato...
        qs = qs.filter(contrato=contrato)  # ...filtra
    if estado:  # Si se eligió estado...
        qs = qs.filter(estado=estado)  # ...filtra
    # Si eligió un rango de fechas, deja solo los equipos que se pueden asignar en TODO ese rango:
    if desde and hasta:
        # equipos que ya tienen una asignación que se cruza con esas fechas,
        ocupados = Asignacion.objects.filter(estado="vigente", desde__lte=hasta, hasta__gte=desde).values("activo")
        # se excluyen esos, los que no están disponibles y los que tienen una OT abierta,
        qs = qs.filter(estado="disponible").exclude(pk__in=ocupados).exclude(ordenes__estado__in=["abierta", "ejecucion", "espera"])
        # y los que les falta un documento vigente para esas fechas.
        qs = [a for a in qs if not a.documentos_faltantes(desde, hasta)]
        ids = [a.pk for a in qs]  # Ids de los que sirven
        # Vuelve a consulta de la base (para poder seguir filtrando y ordenando)
        qs = Activo.objects.filter(pk__in=ids).select_related("tipo", "contrato")
    # Agrega dos columnas calculadas para ordenar:
    return (qs.annotate(
        # primero los disponibles (0) y después el resto (1),
        orden_estado=Case(When(estado="disponible", then=Value(0)), default=Value(1), output_field=IntegerField()),
        # margen = cuánto le falta para el aviso de mantención (más margen = puede trabajar más tiempo).
        margen=F("ultima_mantencion_en") + F("umbral_aviso") - F("lectura_actual"),
    # Orden final: disponibles primero, luego más margen, luego por patente.
    ).order_by("orden_estado", "-margen", "codigo"))


# CONSULTA DE FLOTA: el usuario filtra equipos y ve cuáles sirven.
# Sesión iniciada + permiso para ver equipos.
# ¿POR QUÉ ASÍ? Los filtros viajan por GET (en la dirección) y no por POST: así la búsqueda se puede recargar, guardar
# como marcador o compartir, y no modifica datos. Si no hay resultados, se SUGIEREN otras fechas u otro contrato: el
# usuario no queda en una página vacía sin saber qué hacer.
@login_required
@permission_required("core.view_activo", raise_exception=True)
def consulta_flota(request):
    # Formulario de filtros (viene en la dirección, por GET).
    form = ConsultaFlotaForm(request.GET or None)
    # Solo los equipos que este usuario puede ver.
    base = activos_visibles(request.user)
    resultados, sugerencias_fechas, sugerencias_contrato = None, [], []  # Sin resultados ni sugerencias todavía
    # Si el usuario envió filtros y son válidos...
    if form.is_bound and form.is_valid():
        f = form.cleaned_data  # Filtros ya validados
        # ...aplica los filtros.
        resultados = filtrar_flota(base, f["tipo"], f["contrato"], f["estado"], f["desde"], f["hasta"])
        # Si no hay ningún equipo que sirva, el sistema SUGIERE alternativas:
        if not resultados.exists():
            # con fechas: busca las 2 primeras semanas siguientes donde sí haya equipos,
            if f["desde"] and f["hasta"]:
                largo = (f["hasta"] - f["desde"]).days  # Días que dura el pedido
                for semanas in range(1, 13):  # Prueba las próximas 12 semanas
                    d = f["desde"] + timedelta(weeks=semanas)  # Nuevo inicio
                    h = d + timedelta(days=largo)  # Nuevo término
                    # ¿Cuántos equipos hay en esas fechas?
                    n = filtrar_flota(base, f["tipo"], f["contrato"], f["estado"], d, h).count()
                    if n:  # Si hay alguno...
                        sugerencias_fechas.append({"desde": d, "hasta": h, "cantidad": n})  # ...se sugiere
                        if len(sugerencias_fechas) == 2:  # Con 2 sugerencias basta...
                            break  # ...deja de buscar
            # con contrato: muestra equipos de otros contratos que sí cumplen.
            if f["contrato"]:
                # Mismos equipos en OTROS contratos
                otros = filtrar_flota(base, f["tipo"], None, f["estado"], f["desde"], f["hasta"]).exclude(contrato=f["contrato"])
                sugerencias_contrato = list(otros[:6])  # Hasta 6 sugerencias
    # Muestra la página con los resultados y las sugerencias.
    return render(request, "core/consulta_flota.html", {
        "form": form, "resultados": resultados, "criterio": CRITERIO_ORDEN,
        "sugerencias_fechas": sugerencias_fechas, "sugerencias_contrato": sugerencias_contrato,
    })


# ---------------------------------------------------------------------------
# Reporte de entrega (RQ-17)
# ---------------------------------------------------------------------------
# ¿POR QUÉ ASÍ? Después de guardar se REDIRIGE (patrón Post/Redirect/Get) en vez de mostrar la página directo:
# si el operador recarga, el navegador no reenvía el formulario y no se duplica el reporte.
# ¿POR QUÉ ASÍ? El reporte va en 3 pasos (equipo y lectura → revisión → fotos) porque se llena en un celular, con
# guantes y al final de la jornada: pantallas cortas cansan menos que un formulario largo.
# REPORTE DE ENTREGA: el operador anota km/horas, la condición del equipo y fotos.
# Guardia 1: sesión iniciada.
@login_required
# Guardia 2: permiso para registrar lecturas (el operador lo tiene; bodega no). Si no, 403.
@permission_required("core.add_lectura", raise_exception=True)
def reporte_entrega(request):
    # POST = el usuario apretó 'Enviar'. (Si es GET, solo se muestra el formulario vacío, más abajo.)
    if request.method == "POST":
        # Arma el formulario con lo escrito (POST) y las fotos (FILES).
        form = ReporteEntregaForm(request.POST, request.FILES, usuario=request.user)
        # is_valid() ejecuta todas las revisiones de forms.py (lectura menor, falla sin descripción, fotos > 5 MB...).
        if form.is_valid():
            # Identificador único de este envío, generado por el navegador.
            token = form.cleaned_data.get("uuid_envio")
            # Si ya existe una lectura con ese identificador, es un reenvío (doble clic o reintento sin señal).
            # ¿POR QUÉ ASÍ? Código único por envío (uuid): con mala señal en faena el operador aprieta 'Enviar' dos veces o el
            # celular reintenta. Sin esto quedarían dos lecturas iguales; con esto, el segundo envío se ignora (idempotencia).
            if token and Lectura.objects.filter(uuid_envio=token).exists():
                # No se guarda dos veces: solo avisa y vuelve.
                messages.info(request, "Este reporte ya había sido registrado; no se guardó dos veces.")
                return redirect("reporte_entrega")  # Vuelve al formulario vacío
            # Aquí quedará la OT si se reporta una falla.
            ot = None
            try:  # Intenta guardar
                # transaction.atomic = 'todo o nada': si algo falla a mitad de camino, no queda nada guardado a medias.
                # CONCEPTO · transaction.atomic(): 'todo o nada'. Si una línea de adentro falla, la base deshace TODO lo del bloque;
                #   así nunca queda, por ejemplo, una lectura guardada sin su auditoría.
                with transaction.atomic():
                    # Arma la lectura con los datos del formulario, todavía sin guardarla...
                    lectura = form.save(commit=False)
                    # ...le pone como autor al usuario que está conectado...
                    lectura.autor = request.user
                    # ...y ahora sí la guarda.
                    lectura.save()
                    # Guarda cada foto adjunta, asociada a la lectura.
                    for imagen in form.cleaned_data["fotos"]:
                        FotoLectura.objects.create(lectura=lectura, imagen=imagen)  # Guarda la foto

                    # El equipo al que pertenece la lectura.
                    activo = lectura.activo
                    # ¿El equipo ya estaba sobre el umbral ANTES de esta lectura? (para no repetir el aviso)
                    avisaba_antes = activo.requiere_aviso
                    # Solo si la lectura es MAYOR se actualiza el km/horas del equipo.
                    if lectura.valor > activo.lectura_actual:  # una lectura menor nunca reduce la vigente
                        # Nuevo km/horas vigente del equipo.
                        activo.lectura_actual = lectura.valor
                        # Guarda solo ese campo.
                        activo.save(update_fields=["lectura_actual"])
                    # Deja constancia en la auditoría: quién, qué y cuándo.
                    auditar(request.user, "Registrar lectura", activo, f"{lectura.valor} {activo.unidad}")

                    # Si se reportó una falla...
                    if lectura.reporta_falla or lectura.condicion == "falla":
                        # ...se crea automáticamente una OT correctiva (regla del negocio en servicios.py).
                        ot = servicios.abrir_ot(activo, request.user, tipo="correctiva",
                                                diagnostico=lectura.observaciones, lectura_origen=lectura)
                        # ...y también queda en la auditoría.
                        auditar(request.user, "Crear OT por falla", ot, f"Origen: lectura {lectura.pk}")
            # Si la base de datos rechaza el guardado por duplicado (dos envíos al mismo tiempo)...
            except IntegrityError:
                # ...se avisa sin mostrar un error técnico.
                messages.info(request, "Este reporte ya había sido registrado; no se guardó dos veces.")
                return redirect("reporte_entrega")  # Vuelve al formulario vacío (PRG)

            # Si se creó una OT por falla...
            if ot:
                # ...se avisa a Mantenimiento por correo y en la plataforma.
                servicios.aviso_falla(lectura, ot)
                # Mensaje con el número de la OT creada
                messages.info(request, f"Se creó la orden {ot.numero} a partir del reporte de falla.")
            # Mensaje verde de éxito.
            messages.success(
                request, f"La lectura de {_miles(lectura.valor)} {activo.unidad} de {activo.codigo} se registró correctamente."
            )
            # Observer: la vista solo anuncia el hecho; los receptores de core/signals.py deciden qué hacer
            # ¿POR QUÉ ASÍ? Patrón Observer: la vista solo ANUNCIA 'se registró una lectura' y no sabe quién escucha. Si mañana
            # hay que mandar un SMS además del correo, se agrega otro receptor en signals.py sin tocar esta vista (CR-002).
            lectura_registrada.send(sender=Lectura, lectura=lectura, activo=activo, avisaba_antes=avisaba_antes)
            # Si el equipo quedó sobre el umbral y no tiene OT preventiva abierta, se muestra un aviso amarillo.
            if activo.requiere_aviso and not activo.tiene_ot_preventiva_abierta:
                # Mensaje del umbral
                mensaje = "{} alcanzó el umbral de aviso ({} {}). Mantenimiento fue avisado para programar la mantención de {} {}."
                # Si el usuario puede crear OT, el aviso incluye el enlace 'Crear OT'.
                if request.user.has_perm("core.add_ordentrabajo"):
                    mensaje += ' <a href="{}">Crear OT</a>'  # Enlace para crear la OT
                # format_html arma el mensaje escapando los datos (evita que se inyecte HTML).
                messages.warning(request, format_html(
                    mensaje, activo.codigo, _miles(activo.proximo_aviso), activo.unidad,
                    _miles(activo.proxima_mantencion), activo.unidad, reverse("crear_ot_preventiva", args=[activo.pk]),
                ))
            # Vuelve al formulario vacío para el siguiente reporte.
            return redirect("reporte_entrega")
        # Si el formulario tuvo errores: mensaje rojo arriba y los errores junto a cada campo (lo escrito no se pierde).
        messages.error(request, "Revise los campos marcados antes de enviar. Lo que escribió se mantiene.")
    # GET = el usuario recién entra a la página.
    else:
        # Formulario vacío con un identificador único nuevo (uuid) para evitar envíos duplicados.
        form = ReporteEntregaForm(initial={"uuid_envio": uuid.uuid4()}, usuario=request.user)

    # Km/horas actuales de cada equipo, para mostrárselos al operador mientras escribe.
    ultimas = {a.pk: f"{_miles(a.lectura_actual)} {a.unidad}" for a in activos_visibles(request.user)}
    # Muestra la página del reporte.
    return render(request, "core/reporte_entrega.html", {"form": form, "ultimas": ultimas, "ahora": timezone.localdate()})


# ---------------------------------------------------------------------------
# Órdenes de trabajo (RQ-19, RQ-20, RQ-21)
# ---------------------------------------------------------------------------
# LISTA DE OT, con filtro por estado y de a 50 por página.
# Sesión iniciada + permiso para VER órdenes de trabajo (el operador no lo tiene).
# ¿POR QUÉ ASÍ? Vistas como funciones (def) y no clases: cada vista se lee de arriba a abajo como una receta, más
# fácil de explicar y mantener para el equipo. Se usan clases solo donde Django ya trae una (login, contraseña).
@login_required
@permission_required("core.view_ordentrabajo", raise_exception=True)
def lista_ordenes(request):
    # Estado elegido en el filtro (vacío = todas).
    estado = request.GET.get("estado", "")
    # Todas las OT con sus costos calculados, de la más nueva a la más antigua.
    ordenes = OrdenTrabajo.objects.select_related("activo", "responsable", "contrato").con_costos().order_by("-creada", "-pk")
    if estado:  # Si se eligió estado...
        ordenes = ordenes.filter(estado=estado)  # ...filtra
    # Paginación: 50 OT por página.
    pagina = Paginator(ordenes, 50).get_page(request.GET.get("pagina"))
    # Muestra la lista
    return render(request, "core/lista_ordenes.html",
                  {"ordenes": pagina, "pagina": pagina, "estado": estado, "estados": OrdenTrabajo.ESTADOS})


# ¿POR QUÉ ASÍ? La OT preventiva se crea con POST y una página de confirmación, nunca al abrir un enlace (GET):
# un enlace en un correo o un navegador que 'precarga' páginas no debe crear OT sin que nadie lo decida.
# CREAR OT PREVENTIVA de un equipo.
# Guardias: sesión + permiso para crear OT.
@login_required
@permission_required("core.add_ordentrabajo", raise_exception=True)
# Solo acepta GET (ver) y POST (crear).
@require_http_methods(["GET", "POST"])
def crear_ot_preventiva(request, pk):
    """GET muestra una confirmación; solo POST crea la OT. Nunca se crean dos OT preventivas abiertas (RQ-19)."""
    # Busca el equipo; si no existe, error 404.
    # CONCEPTO · get_object_or_404: busca un registro por su id; si no existe responde 404 (página no encontrada)
    #   en vez de caerse con un error 500.
    activo = get_object_or_404(Activo, pk=pk)
    # ¿Ya tiene una OT preventiva sin cerrar?
    abierta = activo.ordenes.filter(tipo="preventiva").exclude(estado="cerrada").first()
    # Si ya tiene una, NO crea otra: avisa y lleva a la existente.
    if abierta:
        # Mensaje
        messages.info(request, f"{activo.codigo} ya tiene la orden preventiva {abierta.numero} abierta; no se creó otra.")
        return redirect("editar_ot", pk=abierta.pk)  # Va a la OT que ya existe
    # Formulario con el costo estimado.
    form = CrearOTPreventivaForm(request.POST or None)
    # Con GET (o datos inválidos) solo muestra la confirmación: entrar a la página nunca crea una OT.
    if request.method == "GET" or not form.is_valid():
        return render(request, "core/confirmar_ot.html", {"activo": activo, "form": form})  # Página de confirmación

    # Todo o nada (transacción).
    try:
        with transaction.atomic():  # Todo o nada
            # Vuelve a leer el equipo desde la base de datos...
            activo = Activo.objects.get(pk=pk)
            # ...y revisa otra vez si ya hay una preventiva (por si dos personas apretaron al mismo tiempo).
            if activo.ordenes.filter(tipo="preventiva").exclude(estado="cerrada").exists():
                raise IntegrityError  # Se cancela como si la base lo hubiera rechazado
            # Crea la OT con la regla del negocio de servicios.py.
            ot = servicios.abrir_ot(
                activo, request.user, tipo="preventiva", responsable=request.user, fecha_inicio=timezone.localdate(),
                costo_estimado=form.cleaned_data["costo_estimado"],
                diagnostico=f"Mantención preventiva de {_miles(activo.proxima_mantencion)} {activo.unidad} según manual.",
            )
            # Queda en la auditoría.
            auditar(request.user, "Crear OT preventiva", ot)
    # Si la base de datos detectó una preventiva duplicada (restricción única), no se crea otra.
    except IntegrityError:
        messages.info(request, f"{activo.codigo} ya tiene una orden preventiva abierta; no se creó otra.")  # Mensaje
        return redirect("hoja_vida", pk=activo.pk)  # Vuelve a la hoja de vida
    # Mensaje verde y va a la OT recién creada.
    messages.success(request, f"Se creó la orden {ot.numero} para {activo.codigo}. El equipo quedó «En mantención».")
    return redirect("editar_ot", pk=ot.pk)  # Va a la OT recién creada


# ¿Este usuario puede cerrar OT? Solo el rol Mantenimiento con el permiso 'cerrar_ordentrabajo'.
# ¿POR QUÉ ASÍ? Doble condición (rol Mantenimiento + permiso de cierre): aunque por error se le diera el permiso a
# otro grupo, el rol sigue impidiendo el cierre. Está en una función para usar la MISMA regla en la vista y en la
# plantilla (mostrar u ocultar el botón).
def _puede_cerrar(usuario):
    """RQ-21: solo Mantenimiento cierra la OT."""
    # Solo Mantenimiento con el permiso de cierre
    return rol_de(usuario) == "Mantenimiento" and usuario.has_perm("core.cerrar_ordentrabajo")


# EDITAR UNA OT: datos, repuestos/servicios con sus costos, evidencias (fotos) y cierre.
# Guardias: sesión + permiso para modificar OT (Mantenimiento y Bodega lo tienen).
# ¿POR QUÉ ASÍ? Una sola pantalla para la OT con dos botones (Guardar / Validar y cerrar): mantención trabaja la OT
# durante días guardando avances, y solo al final pasa por las validaciones fuertes del cierre.
@login_required
@permission_required("core.change_ordentrabajo", raise_exception=True)
def editar_ot(request, pk):
    # Busca la OT; si no existe, 404.
    ot = get_object_or_404(OrdenTrabajo.objects.select_related("activo", "contrato"), pk=pk)
    # Datos que siempre se muestran: la OT, el desglose de costos y el historial de aprobaciones.
    contexto_base = {"ot": ot, "costos": ot.costos_por_categoria(), "aprobaciones": ot.aprobaciones.all()}

    # Si la OT ya está cerrada, se muestra solo para leer (no se puede modificar).
    if ot.cerrada:
        # Mensaje informativo
        messages.info(request, f"La orden {ot.numero} está cerrada y se muestra en modo solo lectura.")
        # Muestra la OT sin poder editar
        return render(request, "core/editar_ot.html", {**contexto_base, "solo_lectura": True})

    # ¿El usuario puede cerrar? (para mostrar o no el botón 'Validar y cerrar').
    puede_cerrar = _puede_cerrar(request.user)
    # Formulario de la OT con sus datos actuales.
    # v2.2: Bodega ve la OT pero solo puede tocar los repuestos y sus costos (los datos de la OT quedan bloqueados).
    form = OrdenTrabajoForm(request.POST or None, instance=ot, solo_items=rol_de(request.user) == "Bodega")
    # En 'responsable' solo aparecen personas activas de Mantenimiento (lo define OrdenTrabajoForm, v2.2).
    # Formset = varios formularios juntos: uno por cada repuesto o servicio de la OT.
    items = ItemFormSet(request.POST or None, instance=ot, prefix="items")
    # Formulario para subir fotos de evidencia.
    # v2.2: se le dice cuántas fotos tiene ya la OT, para respetar el máximo de 5 por OT.
    evidencias = EvidenciasForm(request.POST or None, request.FILES or None, ya_subidas=ot.evidencias.count())

    # Si apretó un botón (Guardar o Cerrar)...
    if request.method == "POST":
        # ...¿cuál botón? 'guardar' o 'cerrar'.
        accion = request.POST.get("accion")
        # SEGURIDAD: si intenta cerrar sin ser Mantenimiento (aunque haya enviado la petición a mano)...
        if accion == "cerrar" and not puede_cerrar:
            # ...queda registrado el intento en la auditoría...
            auditar(request.user, "Intento de cierre denegado", ot)
            # ...y se responde 403. El botón ni siquiera aparece para bodega, pero igual se controla aquí.
            raise PermissionDenied
        # Si los tres formularios son válidos...
        if form.is_valid() and items.is_valid() and evidencias.is_valid():
            error_cierre = None  # Sin errores todavía
            # Para CERRAR se exigen más cosas:
            if accion == "cerrar":
                lectura_cierre = form.cleaned_data.get("lectura_al_cierre")  # Lectura al cierre escrita
                # los trabajos realizados escritos,
                if not form.cleaned_data.get("trabajos_realizados"):
                    # Error junto al campo
                    form.add_error("trabajos_realizados", "Registre los trabajos realizados antes de cerrar la OT.")
                    error_cierre = True  # Hay error
                # la lectura del equipo al cierre,
                if lectura_cierre is None:
                    form.add_error("lectura_al_cierre", "Ingrese la lectura del equipo al cierre.")  # Error
                    error_cierre = True  # Hay error
                # que esa lectura no sea menor que la que tiene el equipo,
                elif lectura_cierre < ot.activo.lectura_actual:
                    # Error
                    form.add_error("lectura_al_cierre", f"No puede ser menor que la lectura vigente ({_miles(ot.activo.lectura_actual)} {ot.activo.unidad}).")
                    error_cierre = True  # Hay error
                # el costo estimado,
                if form.cleaned_data.get("costo_estimado") is None:
                    form.add_error("costo_estimado", "Registre el costo estimado de la OT.")  # Error
                    error_cierre = True  # Hay error
                # y que TODOS los repuestos/servicios tengan su costo real.
                if any(f.cleaned_data and not f.cleaned_data.get("DELETE") and f.cleaned_data.get("costo_real") is None
                       for f in items.forms if f.has_changed() or f.instance.pk):
                    # Mensaje rojo
                    messages.error(request, "Para cerrar la OT, todos los repuestos y servicios deben tener costo real.")
                    error_cierre = True  # Hay error
            # Si no hubo errores, se guarda todo junto (transacción):
            if not error_cierre:
                with transaction.atomic():  # Todo o nada
                    # los datos de la OT,
                    ot = form.save(commit=False)
                    # quién la modificó,
                    ot.modificada_por = request.user
                    ot.save()  # Guarda la OT
                    # los repuestos/servicios,
                    items.save()
                    # las fotos de evidencia,
                    for imagen in evidencias.cleaned_data["evidencias"]:
                        EvidenciaOT.objects.create(orden=ot, imagen=imagen)  # Guarda la foto
                    # y el registro en la auditoría.
                    auditar(request.user, "Modificar OT", ot)
                    # Si solo guardó, recalcula el estado del equipo (disponible, en mantención, detenido...).
                    if accion != "cerrar":
                        ot.activo.recalcular_estado()  # Estado del equipo actualizado
                # Si era cierre, sigue en _cerrar_ot (revisa el 15 % de los costos).
                if accion == "cerrar":
                    return _cerrar_ot(request, ot)  # Revisa la regla del 15 % y cierra (o pide aprobación)
                messages.success(request, f"Los cambios de {ot.numero} se guardaron correctamente.")  # Mensaje verde
                return redirect("editar_ot", pk=ot.pk)  # Vuelve a la OT (PRG)
        # Si algún formulario tuvo errores: mensaje rojo y lo escrito se mantiene.
        else:
            # Mensaje rojo
            messages.error(request, "Revise los campos marcados antes de guardar. Lo que escribió se mantiene.")

    # Muestra la página de la OT.
    return render(request, "core/editar_ot.html", {
        **contexto_base, "form": form, "items": items, "evidencias": evidencias, "puede_cerrar": puede_cerrar,
        "fotos_disponibles": max(MAX_FOTOS - ot.evidencias.count(), 0),
    })


# CIERRE DE OT. Regla de EMSE: si el costo real supera en más de 15 % lo estimado, necesita aprobación.
# ¿POR QUÉ ASÍ? Regla del 15 %: si el costo real supera lo estimado en más de 15 %, la OT espera aprobación de
# administración. El 15 % lo fija el requerimiento RQ-21: es el margen aceptado como variación normal de precios.
# Se controla en el servidor (no en la pantalla) para que nadie pueda cerrar una OT cara saltándose la regla.
def _cerrar_ot(request, ot):
    """Cierra la OT o, si el total supera en más de 15 % lo estimado, la deja esperando aprobación (RQ-21)."""
    # Relee la OT para tener los totales recién guardados.
    ot.refresh_from_db()
    # Total real incluyendo T5 (12 %).
    total = ot.total_con_t5
    # ¿Supera el 15 % y no tiene una aprobación vigente?
    if ot.supera_estimado and not ot.aprobacion_vigente():
        # ¿Ya hay una solicitud de aprobación pendiente?
        pendiente = ot.aprobaciones.filter(estado="pendiente").first()
        # Si no hay, o el total cambió desde que se pidió...
        if pendiente is None or pendiente.monto_real != total:
            # ...la solicitud anterior queda 'observada' (reemplazada)...
            if pendiente:
                # Marca la anterior como reemplazada
                pendiente.estado, pendiente.motivo = "observada", "Reemplazada por un nuevo total."
                pendiente.save(update_fields=["estado", "motivo"])  # Guarda solo esos campos
            # ...y se crea una solicitud nueva con el monto estimado y el real,
            pendiente = AprobacionCosto.objects.create(
                orden=ot, monto_estimado=ot.costo_estimado, monto_real=total, solicitada_por=request.user)
            # ...queda en la auditoría,
            auditar(request.user, "Solicitar aprobación de costo", ot, f"Estimado {ot.costo_estimado}, real {total}")
            # ...y se avisa a administración por correo y en la plataforma.
            servicios.aviso_costo(pendiente)
        # Mensaje amarillo: la OT NO se cierra hasta que administración apruebe.
        messages.warning(request, f"El total ({'$' + _miles(total)}) supera en más de 15 % lo estimado "
                                  f"({'$' + _miles(ot.costo_estimado)}). La OT no se cierra hasta que administración lo apruebe.")
        return redirect("editar_ot", pk=ot.pk)  # Vuelve a la OT

    # Si no supera el 15 % (o ya fue aprobado), se cierra. Todo o nada:
    with transaction.atomic():
        activo = ot.activo  # Equipo de la OT
        # estado 'cerrada',
        ot.estado = "cerrada"
        # fecha de término (hoy, si no tenía),
        ot.fecha_termino = ot.fecha_termino or timezone.localdate()
        ot.modificada_por = request.user  # Quién la cerró
        ot.save()  # Guarda
        # el km/horas del equipo nunca baja (se queda con el mayor),
        activo.lectura_actual = max(activo.lectura_actual, ot.lectura_al_cierre)
        # si era preventiva, la próxima mantención se calcula desde la lectura de este cierre,
        if ot.tipo == "preventiva":
            activo.ultima_mantencion_en = ot.lectura_al_cierre  # la pauta se recalcula desde la lectura de cierre
        # Guarda la nueva lectura y la última mantención
        activo.save(update_fields=["lectura_actual", "ultima_mantencion_en"])
        # recalcula el estado del equipo (por ejemplo, vuelve a 'Disponible'),
        activo.recalcular_estado()
        # y queda en la auditoría.
        auditar(request.user, "Cerrar OT", ot)
    # Avisa que la OT se cerró.
    servicios.aviso_ot_cerrada(ot)
    messages.success(request, f"La orden {ot.numero} se cerró correctamente.")  # Mensaje verde
    return redirect("hoja_vida", pk=ot.activo.pk)  # Va a la hoja de vida del equipo


# APROBAR O RECHAZAR un costo que superó el 15 %.
# Guardias: sesión + permiso para aprobar costos.
# ¿POR QUÉ ASÍ? Doble control (permiso + rol Administrador) porque aprobar un sobrecosto es una decisión económica
# (regla del 15 %). Solo se resuelve si sigue 'pendiente': evita que una aprobación ya rechazada se apruebe después
# reenviando el formulario.
@login_required
@permission_required("core.aprobar_costo_ordentrabajo", raise_exception=True)
def aprobar_costo(request, pk):
    # Doble control: además del permiso, tiene que ser rol Administrador.
    if rol_de(request.user) != "Administrador":
        raise PermissionDenied  # 403
    # Busca la solicitud de aprobación; si no existe, 404.
    aprobacion = get_object_or_404(AprobacionCosto.objects.select_related("orden__activo"), pk=pk)
    form = AprobacionForm(request.POST or None)  # Formulario de decisión
    # Solo se puede resolver si sigue 'pendiente' y el formulario es válido.
    if request.method == "POST" and aprobacion.estado == "pendiente" and form.is_valid():
        # Decisión: aprobada, observada o rechazada.
        aprobacion.estado = form.cleaned_data["decision"]
        # Motivo escrito por el administrador.
        aprobacion.motivo = form.cleaned_data["motivo"]
        # Quién resolvió y cuándo.
        aprobacion.resuelta_por, aprobacion.resuelta_en = request.user, timezone.now()
        aprobacion.save()  # Guarda la decisión
        # Queda en la auditoría.
        auditar(request.user, f"Costo {aprobacion.get_estado_display().lower()}", aprobacion.orden, aprobacion.motivo)
        # Mensaje verde
        messages.success(request, f"El costo de {aprobacion.orden.numero} quedó {aprobacion.get_estado_display().lower()}.")
        return redirect("panel")  # Vuelve al panel
    # Si es GET, muestra la solicitud con su historial.
    return render(request, "core/aprobar_costo.html", {"aprobacion": aprobacion, "form": form,
                                                       "historial": aprobacion.orden.aprobaciones.all()})


# ---------------------------------------------------------------------------
# Equipos y hoja de vida (RQ-07)
# ---------------------------------------------------------------------------
# v2.3: órdenes posibles de la lista de equipos -> (texto del desplegable, columnas de order_by).
# ¿POR QUÉ ASÍ? Un diccionario en un solo lugar: la vista (lista blanca), la plantilla (opciones) y las pruebas usan las
# mismas claves. Cada orden termina en 'codigo' para que dos equipos empatados salgan siempre en el mismo orden (si no,
# al cambiar de página podría repetirse o saltarse un equipo).
# 'Fecha de registro' usa el número interno (pk): crece con cada equipo registrado, así que no hace falta una columna
# de fecha nueva ni una migración.
ORDEN_ACTIVOS = {
    "codigo": ("Código (A-Z)", ["codigo"]),
    "nombre": ("Nombre (A-Z)", ["nombre", "codigo"]),
    "recientes": ("Fecha de registro (más recientes primero)", ["-pk"]),
    "antiguos": ("Fecha de registro (más antiguos primero)", ["pk"]),
    "lectura": ("Lectura actual (mayor primero)", ["-lectura_actual", "codigo"]),
    "proxima": ("Próxima mantención (más cercana primero)", ["falta", "codigo"]),
    "anio": ("Año del equipo (más nuevos primero)", ["-anio", "codigo"]),
}

# LISTA DE EQUIPOS con búsqueda y filtros.
# Guardias: sesión + permiso para ver equipos.
# ¿POR QUÉ ASÍ? La lista parte de activos_visibles(): un operador solo ve los equipos de su contrato aunque cambie la
# dirección. La búsqueda usa icontains (no distingue mayúsculas) porque en faena se escribe 'cm-01' o 'CM-01'
# indistintamente.
@login_required
@permission_required("core.view_activo", raise_exception=True)
def lista_activos(request):
    # Solo los equipos que el usuario puede ver (el operador, solo los de su contrato).
    qs = activos_visibles(request.user).select_related("contrato", "tipo")
    # Texto buscado, estado y tipo elegidos.
    q, estado, tipo = request.GET.get("q", "").strip(), request.GET.get("estado", ""), request.GET.get("tipo", "")
    # Busca en patente, nombre, marca o modelo.
    if q:
        # Busca en código, nombre, marca o modelo
        qs = qs.filter(Q(codigo__icontains=q) | Q(nombre__icontains=q) | Q(marca__icontains=q) | Q(modelo__icontains=q))
    # isdigit() comprueba que el tipo sea un número antes de usarlo (evita errores con valores raros).
    if tipo.isdigit():
        qs = qs.filter(tipo_id=int(tipo))  # Filtra por tipo
    # v2.3: los cuadros de resumen se calculan con la búsqueda y el tipo, pero ANTES de filtrar por estado: así, al
    # pinchar «En mantención», los demás cuadros siguen mostrando cuántos hay de cada cosa (no quedan en 0).
    resumen = resumen_flota(qs)
    if estado:  # Si se eligió estado...
        qs = qs.filter(estado=estado)  # ...filtra
    # v2.3: cuadro «Asignados»: solo equipos con una asignación vigente que incluye hoy.
    # ¿POR QUÉ ASÍ? Se acepta solo el valor '1' (lista blanca), igual que el orden: cualquier otro valor se ignora.
    asignados = request.GET.get("asignados") == "1"
    if asignados:
        hoy = timezone.localdate()
        qs = qs.filter(asignaciones__estado="vigente", asignaciones__desde__lte=hoy, asignaciones__hasta__gte=hoy).distinct()
    # v2.3: orden elegido por el usuario. Solo se aceptan las claves de ORDEN_ACTIVOS (lista blanca).
    # ¿POR QUÉ ASÍ? Se recibe una CLAVE ('codigo', 'recientes'...) y no el nombre de la columna: si alguien escribe
    # ?orden=password en la dirección, no existe en la lista y se usa el orden por código. Nunca se ordena por un
    # texto que venga del usuario. Alternativa descartada: order_by(request.GET['orden']); daría error 500 con una
    # columna inexistente y permitiría ordenar por columnas que no se muestran.
    orden = request.GET.get("orden", "codigo")
    if orden not in ORDEN_ACTIVOS:  # Clave desconocida...
        orden = "codigo"  # ...se usa el orden por defecto
    if orden == "proxima":
        # 'Lo que falta para la mantención' se calcula en la base (última + intervalo - lectura actual) para ordenar
        # todos los equipos en una sola consulta.
        qs = qs.annotate(falta=ExpressionWrapper(
            F("ultima_mantencion_en") + F("intervalo") - F("lectura_actual"), output_field=IntegerField()))
    qs = qs.order_by(*ORDEN_ACTIVOS[orden][1])  # Aplica el orden elegido
    # 50 equipos por página.
    pagina = Paginator(qs, 50).get_page(request.GET.get("pagina"))
    # Muestra la lista
    return render(request, "core/lista_activos.html", {
        "activos": pagina, "pagina": pagina, "q": q, "estado": estado, "tipo": tipo, "orden": orden,
        "resumen": resumen, "asignados": asignados,
        "estados": Activo.ESTADOS, "tipos": TipoEquipo.objects.filter(activos__isnull=False).distinct(),
        "ordenes": [(clave, nombre) for clave, (nombre, _) in ORDEN_ACTIVOS.items()],
        # 'filtrado' muestra el botón Limpiar: también cuenta un orden distinto del de siempre.
        "filtrado": bool(q or estado or tipo or asignados or orden != "codigo"),
    })


# HOJA DE VIDA de un equipo: datos, mantenciones, lecturas, costos, documentos e historial.
# Guardias: sesión + permiso para ver equipos.
# ¿POR QUÉ ASÍ? El equipo se busca DENTRO de activos_visibles(): si un operador cambia el número en la dirección
# recibe 404, no 403, para no confirmar que ese equipo existe. Las pestañas se controlan por permiso en el servidor:
# pedir ?tab=costos sin permiso muestra lecturas. Ocultar la pestaña en el HTML no bastaría.
@login_required
@permission_required("core.view_activo", raise_exception=True)
def hoja_vida(request, pk):
    # Busca el equipo ENTRE LOS QUE EL USUARIO PUEDE VER: si un operador cambia el número en la dirección, recibe 404.
    activo = get_object_or_404(activos_visibles(request.user).select_related("tipo", "contrato"), pk=pk)
    # ¿Puede ver costos? (el operador no)
    ve_costos = request.user.has_perm("core.view_itemot")
    # ¿Puede ver documentos?
    ve_documentos = request.user.has_perm("core.view_documentoequipo")
    # Pestaña elegida; por defecto 'mantenciones' (o 'lecturas' para quien no ve costos).
    tab = request.GET.get("tab", "mantenciones" if ve_costos else "lecturas")
    # Si alguien sin permiso pide la pestaña de costos, se le muestra lecturas.
    if tab == "costos" and not ve_costos:
        tab = "lecturas"  # Si la pestaña no existe, la primera
    # v2.3: «Dónde estuvo» muestra los contratos (faenas) por los que pasó el equipo.
    # ¿POR QUÉ ASÍ? Se exige el permiso view_asignacion (Administrador y Mantenimiento): el operador no debe ver a qué
    # otros contratos fue el equipo (confidencialidad entre contratos, RQ-04). Igual que con costos, si alguien pide
    # ?tab=ubicaciones sin permiso, el servidor muestra lecturas: ocultar la pestaña en el HTML no bastaría.
    ve_asignaciones = request.user.has_perm("core.view_asignacion")
    if tab == "ubicaciones" and not ve_asignaciones:
        tab = "lecturas"
    # Filtros de fecha y tipo.
    desde, hasta, tipo = request.GET.get("desde", ""), request.GET.get("hasta", ""), request.GET.get("tipo", "")

    # OT del equipo con sus costos.
    ordenes = activo.ordenes.select_related("responsable", "contrato").con_costos()
    # Lecturas del equipo con su autor y fotos.
    lecturas = activo.lecturas.select_related("autor").prefetch_related("fotos")
    # Aplica los filtros de fecha; si la fecha viene mal escrita, se ignora (no se cae la página).
    try:
        if desde:  # Si hay fecha 'desde'...
            # ...filtra OT y lecturas
            ordenes, lecturas = ordenes.filter(creada__date__gte=desde), lecturas.filter(fecha__date__gte=desde)
        if hasta:  # Si hay fecha 'hasta'...
            ordenes, lecturas = ordenes.filter(creada__date__lte=hasta), lecturas.filter(fecha__date__lte=hasta)  # ...filtra
        list(ordenes[:1])  # Fuerza la consulta aquí para detectar una fecha inválida
    # Fecha mal escrita: mensaje de error y listas vacías, sin que se caiga la página.
    except (ValidationError, ValueError):
        messages.error(request, "Las fechas del filtro no son válidas.")  # Mensaje rojo
        ordenes, lecturas = activo.ordenes.none().con_costos(), activo.lecturas.none()  # Listas vacías
    # Filtro por tipo de OT...
    if tipo in ("preventiva", "correctiva"):
        ordenes = ordenes.filter(tipo=tipo)  # Filtra OT por tipo
    # ...o por condición de la lectura.
    if tipo in ("operativo", "observaciones", "falla"):
        lecturas = lecturas.filter(condicion=tipo)  # Filtra lecturas por condición
    # v2.3: historial de asignaciones (dónde estuvo), del más reciente al más antiguo.
    # ¿POR QUÉ ASÍ? El filtro de fechas muestra las asignaciones que se CRUZAN con el período (empezaron antes de 'hasta'
    # y terminaron después de 'desde'): una asignación de enero a marzo sí aparece si se filtra solo febrero.
    ubicaciones = activo.asignaciones.select_related("contrato", "creada_por").order_by("-desde", "-pk") if ve_asignaciones else []
    if ve_asignaciones:
        try:
            if desde:
                ubicaciones = ubicaciones.filter(hasta__gte=desde)
            if hasta:
                ubicaciones = ubicaciones.filter(desde__lte=hasta)
            list(ubicaciones[:1])  # Fuerza la consulta aquí para detectar una fecha inválida
        except (ValidationError, ValueError):
            ubicaciones = activo.asignaciones.none()  # Fecha inválida: lista vacía (el mensaje rojo ya se mostró)

    # Total gastado en el período filtrado.
    total_periodo = sum(o.total_real for o in ordenes)
    # Cuántos ítems no tienen todavía costo real (para advertir que el total está incompleto).
    pendientes_periodo = sum(o.items_sin_costo_real for o in ordenes)
    # Gasto por categoría T1..T4 de las OT del período.
    por_cat = {
        r["categoria"]: r["t"]
        for r in ItemOT.objects.filter(orden__in=ordenes.values("pk")).values("categoria").annotate(t=Sum("costo_real"))
    }
    # Misma lógica que el panel del administrador: T1..T4 y luego T5 = 12 %.
    desglose = [(nombre, por_cat.get(clave) or 0) for clave, nombre in CATEGORIAS_COSTO]
    subtotal = sum(m for _, m in desglose)  # Suma de las categorías
    variable = round(subtotal * TASA_COSTO_VARIABLE)  # 12 % variable
    desglose.append(("T5 Costo variable (utilities y viajes, 12 %)", variable))  # Agrega la fila
    # Pestañas de la hoja de vida; la de costos solo aparece si el usuario puede verlos.
    # v2.3: las OT se presentan como «Mantenciones (OT)» y se agrega «Dónde estuvo» (historial de asignaciones).
    tabs = [("lecturas", "Lecturas y fotos"), ("mantenciones", "Mantenciones (OT)"), ("fallas", "Fallas")]
    if ve_asignaciones:  # Si su rol puede ver asignaciones...
        tabs.append(("ubicaciones", "Dónde estuvo"))  # ...se agrega la pestaña del historial de contratos
    if ve_costos:  # Si su rol ve costos...
        tabs.append(("costos", "Costos"))  # ...se agrega la pestaña Costos
    # Todos los datos que necesita el HTML de la hoja de vida.
    contexto = {
        "desglose": desglose,
        "total_mantencion": subtotal + variable,
        "pendientes_periodo": pendientes_periodo,
        "activo": activo, "tab": tab, "tabs": tabs, "ve_costos": ve_costos, "ve_documentos": ve_documentos,
        "ubicaciones": ubicaciones, "hoy": timezone.localdate(),
        "ordenes": ordenes, "lecturas": lecturas, "fallas": lecturas.exclude(condicion="operativo"),
        "total_periodo": total_periodo, "desde": desde, "hasta": hasta, "tipo": tipo,
        # Contrato al que está asignado hoy.
        "asignacion": activo.asignacion_vigente(),
        # Documentos que le faltan o están vencidos.
        "faltantes": activo.documentos_faltantes(),
    }
    return render(request, "core/hoja_vida.html", contexto)  # Muestra la hoja de vida


# ---------------------------------------------------------------------------
# Documentos y HSEQ (RQ-09, RQ-10, RQ-11)
# ---------------------------------------------------------------------------
# DOCUMENTOS DE UN EQUIPO: ver los documentos y, si es administrador, subir uno nuevo.
# Guardias: sesión + permiso para ver documentos.
# ¿POR QUÉ ASÍ? Ver documentos y subirlos son permisos distintos: HSEQ revisa, pero solo Administración sube. Si
# alguien sin permiso envía el formulario a mano, se responde 403 aunque el botón no aparezca en su pantalla.
@login_required
@permission_required("core.view_documentoequipo", raise_exception=True)
def documentos_activo(request, pk):
    activo = get_object_or_404(Activo.objects.select_related("tipo"), pk=pk)  # Equipo (o 404)
    # Solo administración sube documentos.
    puede_subir = request.user.has_perm("core.add_documentoequipo") and rol_de(request.user) == "Administrador"
    # El formulario solo existe para quien puede subir.
    form = DocumentoForm(request.POST or None, request.FILES or None, activo=activo) if puede_subir else None
    if request.method == "POST":  # Si apretó Subir...
        # Si alguien sin permiso intenta subir uno (enviando la petición a mano): 403.
        if not puede_subir:
            raise PermissionDenied  # 403
        if form.is_valid():  # Si el formulario es válido...
            # Guarda el documento con el equipo y quién lo subió. Queda 'pendiente' hasta que HSEQ lo revise.
            doc = form.save(commit=False)
            doc.activo, doc.subido_por = activo, request.user  # Equipo y quién lo subió
            doc.save()  # Guarda (queda 'pendiente' de revisión)
            auditar(request.user, "Subir documento", doc)  # Auditoría
            # Mensaje verde
            messages.success(request, f"Se subió {doc.tipo} de {activo.codigo}. Queda pendiente de revisión por HSEQ.")
            return redirect("documentos_activo", pk=activo.pk)  # Vuelve a la página (PRG)
        messages.error(request, "Revise los campos marcados. Lo que escribió se mantiene.")  # Mensaje rojo
    # Muestra los documentos con su historial de revisiones, los exigidos y los que faltan.
    return render(request, "core/documentos.html", {
        "activo": activo, "form": form,
        "documentos": activo.documentos.select_related("tipo", "revisado_por").prefetch_related("revisiones__usuario"),
        "exigidos": activo.tipo.documentos_exigidos.filter(activo=True), "faltantes": activo.documentos_faltantes(),
        # El botón 'Revisar' solo aparece para HSEQ.
        "puede_revisar": rol_de(request.user) == "HSEQ",
    })


# REVISAR UN DOCUMENTO (HSEQ): aprobarlo, observarlo o rechazarlo.
# Guardias: sesión + permiso para revisar documentos.
# ¿POR QUÉ ASÍ? La revisión va dentro de transaction.atomic(): se guardan juntos la decisión, el registro de revisión,
# la auditoría y el recálculo del estado del equipo. Si algo falla, no queda un documento 'aprobado' con el equipo
# todavía bloqueado.
@login_required
@permission_required("core.revisar_documentoequipo", raise_exception=True)
def revisar_documento(request, pk):
    # Doble control: además del permiso, tiene que ser rol HSEQ.
    if rol_de(request.user) != "HSEQ":  # RQ-10: la revisión es de HSEQ (administración solo ve el motivo)
        raise PermissionDenied  # 403
    doc = get_object_or_404(DocumentoEquipo.objects.select_related("activo", "tipo"), pk=pk)  # Documento (o 404)
    form = RevisionDocumentoForm(request.POST or None)  # Formulario de revisión
    # Si apretó Guardar y el formulario es válido, todo junto:
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():  # Todo o nada
            # decisión y motivo,
            doc.estado, doc.motivo = form.cleaned_data["decision"], form.cleaned_data["motivo"]
            # quién lo revisó y cuándo,
            doc.revisado_por, doc.revisado_en = request.user, timezone.now()
            doc.save()  # Guarda
            # una fila en el historial de revisiones,
            revision = RevisionDocumento.objects.create(documento=doc, estado=doc.estado, motivo=doc.motivo, usuario=request.user)
            # la auditoría,
            auditar(request.user, f"Documento {doc.get_estado_display().lower()}", doc, doc.motivo)
            # y recalcula el estado del equipo (si falta un documento, queda 'Bloqueado por documentación').
            doc.activo.recalcular_estado()
        # Si lo observó o rechazó, se avisa a administración.
        if doc.estado in ("observado", "rechazado"):
            # Avisa el resultado (una vez por revisión)
            servicios.aviso_documento(doc, doc.get_estado_display().lower(), doc.motivo, clave=f"doc-rev-{revision.pk}")
        messages.success(request, f"{doc.tipo} de {doc.activo.codigo} quedó «{doc.get_estado_display()}».")  # Mensaje verde
        return redirect("panel")  # Vuelve al panel
    return render(request, "core/revisar_documento.html", {"doc": doc, "form": form})  # Muestra la revisión


# ---------------------------------------------------------------------------
# Asignaciones (RQ-15, RQ-16)
# ---------------------------------------------------------------------------
# ASIGNACIONES: asignar un equipo a un contrato entre dos fechas.
# Guardias: sesión + permiso para crear asignaciones.
# ¿POR QUÉ ASÍ? La vista solo recibe y muestra; la regla (documentos al día, sin OT abierta, sin solape de fechas)
# vive en servicios.crear_asignacion (Facade), porque también la usan las pruebas y el comando de carga. Los motivos
# de rechazo se muestran junto a cada campo para que el usuario sepa qué corregir.
@login_required
@permission_required("core.add_asignacion", raise_exception=True)
def asignaciones(request):
    # Si vino desde un equipo (?activo=5), se deja ese equipo ya elegido.
    form = AsignacionForm(request.POST or None, initial={"activo": request.GET.get("activo")})
    if request.method == "POST" and form.is_valid():  # Si apretó Asignar y está bien escrito...
        d = form.cleaned_data  # Datos validados
        # La regla está en servicios.crear_asignacion: revisa documentos, OT abiertas y que no se cruce con otra asignación.
        try:
            # La regla vive en servicios.py (Facade)
            asignacion = servicios.crear_asignacion(d["activo"], d["contrato"], d["desde"], d["hasta"], request.user)
        # Si la regla rechaza la asignación, cada motivo se muestra junto a su campo.
        except ValidationError as error:
            for campo, errores in error.message_dict.items():  # Cada error de la regla...
                form.add_error(campo if campo in form.fields else None, errores)  # ...se muestra junto a su campo
            # Mensaje rojo
            messages.error(request, "No se pudo registrar la asignación. Revise el detalle junto a cada campo.")
        # Si se pudo, mensaje verde (y servicios ya avisó a los operadores de ese contrato).
        else:
            # Mensaje verde
            messages.success(request, f"{asignacion.activo.codigo} quedó asignado a {asignacion.contrato.denominacion} "
                                      f"del {asignacion.desde:%d-%m-%Y} al {asignacion.hasta:%d-%m-%Y}. Se avisó a sus operadores.")
            return redirect("asignaciones")  # Vuelve a la página (PRG)
    # Lista de asignaciones, de la más reciente a la más antigua, de a 30.
    lista = Asignacion.objects.select_related("activo", "contrato").order_by("-desde")
    pagina = Paginator(lista, 30).get_page(request.GET.get("pagina"))  # 30 por página
    # Muestra la página
    return render(request, "core/asignaciones.html", {"form": form, "asignaciones": pagina, "pagina": pagina,
                                                      "suspender": SuspenderAsignacionForm()})


# SUSPENDER UNA ASIGNACIÓN con su motivo.
# Solo POST: abrir la dirección en el navegador no suspende nada.
# ¿POR QUÉ ASÍ? Suspender y no borrar: la asignación queda en el historial con su motivo (auditoría), y
# @require_POST impide que un simple enlace (GET) suspenda algo por accidente.
@require_POST
@login_required
@permission_required("core.change_asignacion", raise_exception=True)
def suspender_asignacion(request, pk):
    asignacion = get_object_or_404(Asignacion, pk=pk)  # Asignación (o 404)
    form = SuspenderAsignacionForm(request.POST)  # Formulario con el motivo
    if form.is_valid():  # Si escribió el motivo...
        # La regla está en servicios.py (cambia el estado, audita y avisa).
        servicios.suspender_asignacion(asignacion, form.cleaned_data["motivo"], request.user)
        # Mensaje verde
        messages.success(request, f"Se suspendió la asignación de {asignacion.activo.codigo}. Se avisó a sus operadores.")
    else:
        messages.error(request, "Indique el motivo de la suspensión.")  # Mensaje rojo
    return redirect("asignaciones")  # Vuelve a asignaciones


# ---------------------------------------------------------------------------
# Usuarios (RQ-01, RQ-03)
# ---------------------------------------------------------------------------
# LISTA DE USUARIOS.
# Guardia propia: solo el rol Administrador (si no, 403).
# ¿POR QUÉ ASÍ? select_related('perfil') + prefetch_related('groups', 'perfil__contratos') traen todo en 3 consultas
# fijas; sin esto, mostrar 50 usuarios haría más de 100 consultas (problema N+1).
@solo_roles("Administrador")
def usuarios(request):
    # Todos los usuarios con su perfil, rol (grupo) y contratos, ordenados por nombre de usuario.
    lista = User.objects.select_related("perfil").prefetch_related("groups", "perfil__contratos").order_by("username")
    return render(request, "core/usuarios.html", {"usuarios": lista})  # Muestra la lista


# CREAR O EDITAR UNA CUENTA (si viene pk, se edita; si no, es nueva).
# Solo Administrador.
# ¿POR QUÉ ASÍ? Una misma vista sirve para crear y editar (pk opcional): el formulario y las validaciones son los
# mismos y no se duplica código. Se le pasa el editor al formulario para impedir que el Administrador se quite su
# propio rol (v2.2) y deje el sistema sin administrador.
@solo_roles("Administrador")
def usuario_form(request, pk=None):
    usuario = get_object_or_404(User, pk=pk) if pk else None  # Cuenta a editar (o None si es nueva)
    # CuentaForm (forms.py) valida el RUT, que no se repita y la contraseña.
    # v2.2: se indica quién edita, para que el administrador no pueda quitarse su propio rol.
    form = CuentaForm(request.POST or None, usuario=usuario, editor=request.user)
    if request.method == "POST":  # Si apretó Guardar...
        if form.is_valid():  # ...y está bien...
            # Guarda la cuenta,
            u = form.save()
            # y deja constancia en la auditoría.
            auditar(request.user, "Editar cuenta" if usuario else "Crear cuenta", u.username)
            messages.success(request, f"La cuenta {u.username} se guardó correctamente.")  # Mensaje verde
            return redirect("usuarios")  # Vuelve a la lista (PRG)
        messages.error(request, "Revise los campos marcados. Lo que escribió se mantiene.")  # Mensaje rojo
    return render(request, "core/usuario_form.html", {"form": form, "usuario": usuario})  # Muestra el formulario


# ACTIVAR O DESACTIVAR UNA CUENTA. No se borra, para no perder su historial.
# Solo POST + solo Administrador.
# ¿POR QUÉ ASÍ? Las cuentas se DESACTIVAN y no se borran: su nombre sigue en las OT, lecturas y auditoría que
# hizo. Borrarla rompería ese historial (y PROTECT en la base no lo dejaría).
@require_POST
@solo_roles("Administrador")
def usuario_activar(request, pk):
    u = get_object_or_404(User, pk=pk)  # Cuenta (o 404)
    # El administrador no puede desactivarse a sí mismo (quedaría sin nadie que administre).
    if u == request.user:
        messages.error(request, "No puede desactivar su propia cuenta.")  # Mensaje rojo
        return redirect("usuarios")  # Vuelve
    # Invierte el estado: activa -> desactivada, desactivada -> activa.
    u.is_active = not u.is_active
    u.save(update_fields=["is_active"])  # Guarda solo ese campo (nunca se borra la cuenta: conserva su historial)
    # Queda en la auditoría.
    auditar(request.user, "Activar cuenta" if u.is_active else "Desactivar cuenta", u.username)
    messages.success(request, f"La cuenta {u.username} quedó {'activa' if u.is_active else 'desactivada'}. "  # Mensaje verde
                              "Su historial se conserva.")
    return redirect("usuarios")  # Vuelve a la lista


# ---------------------------------------------------------------------------
# Configuración del negocio desde la propia aplicación (RQ-05, RQ-06, RQ-08).
# Reemplaza al administrador técnico de Django: el personal nunca necesita entrar a /admin/.
# ---------------------------------------------------------------------------
# Configuración de los 3 CATÁLOGOS que administra el sistema: contratos, tipos de equipo y tipos de documento.
# Una sola vista (catalogo) sirve para los tres, usando esta tabla de configuración.
CATALOGOS = {
    "contratos": {
        "modelo": Contrato, "form": ContratoForm, "titulo": "Contratos", "singular": "contrato",
        "nuevo": "Nuevo contrato", "buscar": ["numero", "denominacion"], "icono": "📑",
        "columnas": ["Número", "Denominación", "Equipos asignados hoy", "Personas"],
        "ayuda": "Los contratos (o centros de costo) ordenan a qué faena va cada equipo y a quién se le imputa el costo. "
                 "Un contrato desactivado deja de recibir asignaciones; nunca se borra, para conservar el historial.",
    },
    "tipos-equipo": {
        "modelo": TipoEquipo, "form": TipoEquipoForm, "titulo": "Tipos de equipo", "singular": "tipo de equipo",
        "nuevo": "Nuevo tipo de equipo", "buscar": ["nombre"], "icono": "🚜",
        "columnas": ["Nombre", "Documentos exigidos", "Equipos"],
        "ayuda": "Cada tipo de equipo indica qué documentos deben estar aprobados y vigentes para poder asignarlo. "
                 "Si falta alguno, el equipo queda «Bloqueado por documentación».",
    },
    "tipos-documento": {
        "modelo": TipoDocumento, "form": TipoDocumentoForm, "titulo": "Tipos de documento",
        "singular": "tipo de documento", "nuevo": "Nuevo tipo de documento", "buscar": ["nombre"], "icono": "📄",
        "columnas": ["Nombre", "Se exige en"],
        "ayuda": "Documentos que HSEQ revisa (revisión técnica, SOAP, certificaciones…). "
                 "Un tipo desactivado deja de exigirse en todos los equipos.",
    },
}


# Busca la configuración del catálogo pedido; si no existe (dirección inventada), 404.
# ¿POR QUÉ ASÍ? Los catálogos se describen en el diccionario CATALOGOS (modelo, formulario, columnas). Una dirección
# inventada (/catalogo/loquesea/) da 404 en vez de un error 500.
def _conf_catalogo(clave):
    conf = CATALOGOS.get(clave)  # Configuración del catálogo pedido
    if conf is None:  # Si no existe...
        raise Http404  # ...404
    return conf  # Configuración


# Arma las filas de la tabla del catálogo, con columnas calculadas según cuál sea.
# ¿POR QUÉ ASÍ? Las columnas calculadas (personas, equipos asignados hoy) se piden con annotate(Count(...,
# distinct=True)): la base las calcula en la misma consulta. distinct=True evita contar dos veces cuando se cruzan dos
# relaciones.
def _filas_catalogo(clave, qs):
    """Filas de la tabla: (objeto, [celdas]). La primera celda es el enlace para editar."""
    # Contratos: cuántas personas y cuántos equipos asignados hoy.
    if clave == "contratos":
        hoy = timezone.localdate()  # Hoy
        # Cuenta equipos y personas de cada contrato
        qs = qs.annotate(
            n_personas=Count("usuarios", distinct=True),
            n_equipos=Count("asignaciones", distinct=True, filter=Q(
                asignaciones__estado="vigente", asignaciones__desde__lte=hoy, asignaciones__hasta__gte=hoy)),
        )
        return [(o, [o.numero, o.denominacion, o.n_equipos, o.n_personas]) for o in qs]  # Filas de la tabla de contratos
    # Tipos de equipo: qué documentos exige y cuántos equipos hay de ese tipo.
    if clave == "tipos-equipo":
        # Documentos exigidos y cantidad de equipos
        qs = qs.prefetch_related("documentos_exigidos").annotate(
            n_equipos=Count("activos", distinct=True, filter=~Q(activos__estado="baja")))
        # Filas de tipos de equipo
        return [(o, [o.nombre, ", ".join(d.nombre for d in o.documentos_exigidos.all()) or "—", o.n_equipos])
                for o in qs]
    # Tipos de documento: en qué tipos de equipo se exige.
    qs = qs.prefetch_related("tipos_equipo")
    # Filas de tipos de documento
    return [(o, [o.nombre, ", ".join(t.nombre for t in o.tipos_equipo.all()) or "—"]) for o in qs]


# Si cambian los documentos exigidos, recalcula el estado de los equipos afectados (pueden quedar bloqueados).
# ¿POR QUÉ ASÍ? Si se cambia qué documentos exige un tipo de equipo, el estado de esos equipos debe actualizarse AL
# TIRO (puede quedar bloqueado). Esperar a la tarea programada dejaría horas con equipos asignables que no cumplen.
def _recalcular_equipos(activos):
    """Al cambiar qué documentos se exigen, el estado de los equipos afectados se actualiza de inmediato."""
    for activo in activos.exclude(estado="baja").distinct():  # Cada equipo afectado (menos los de baja)...
        activo.recalcular_estado()  # ...recalcula su estado


# CATÁLOGOS (contratos, tipos de equipo, tipos de documento): listar, crear y editar.
# Solo Administrador.
# ¿POR QUÉ ASÍ? Una sola vista genérica para los 3 catálogos (contratos, tipos de equipo, tipos de documento): misma
# pantalla, mismo flujo, distinta configuración.
# Alternativa descartada: 3 vistas y 3 plantillas casi iguales; cada corrección habría que hacerla tres veces.
@solo_roles("Administrador")
def catalogo(request, clave, pk=None):
    # Configuración del catálogo pedido (o 404).
    conf = _conf_catalogo(clave)
    # Si viene pk, se está editando ese elemento.
    objeto = get_object_or_404(conf["modelo"], pk=pk) if pk else None
    nombre_original = str(objeto) if objeto else ""  # Nombre antes del cambio (para la auditoría)
    # El formulario cambia según el catálogo (ContratoForm, TipoEquipoForm o TipoDocumentoForm).
    form = conf["form"](request.POST or None, instance=objeto)
    if request.method == "POST":  # Si apretó Guardar...
        if form.is_valid():  # ...y está bien...
            # Guarda; si es un tipo de equipo, recalcula el estado de sus equipos.
            with transaction.atomic():
                guardado = form.save()  # Guarda
                if clave == "tipos-equipo":  # Si cambió un tipo de equipo...
                    # ...sus equipos recalculan estado (pueden quedar bloqueados)
                    _recalcular_equipos(guardado.activos.all())
            # Queda en la auditoría.
            auditar(request.user, f"{'Editar' if objeto else 'Crear'} {conf['singular']}", guardado)
            messages.success(request, f"El {conf['singular']} «{guardado}» se guardó correctamente.")  # Mensaje verde
            return redirect("catalogo", clave=clave)  # Vuelve al catálogo (PRG)
        messages.error(request, "Revise los campos marcados. Lo que escribió se mantiene.")  # Mensaje rojo

    # Búsqueda y filtro: vigentes, inactivos o todos.
    q, ver = request.GET.get("q", "").strip(), request.GET.get("ver", "vigentes")
    qs = conf["modelo"].objects.all()  # Todos los registros
    if q:  # Si hay búsqueda...
        # Busca el texto en todas las columnas configuradas ('o' entre ellas).
        qs = qs.filter(reduce(or_, [Q(**{f"{c}__icontains": q}) for c in conf["buscar"]]))
    if ver == "vigentes":  # Solo vigentes
        qs = qs.filter(activo=True)  # Filtra
    elif ver == "inactivos":  # Solo inactivos
        qs = qs.filter(activo=False)  # Filtra
    # Muestra el catálogo
    return render(request, "core/catalogo.html", {
        "conf": conf, "clave": clave, "form": form, "objeto": objeto, "nombre_original": nombre_original,
        "filas": _filas_catalogo(clave, qs), "q": q, "ver": ver,
        "n_inactivos": conf["modelo"].objects.filter(activo=False).count(),
    })


# ACTIVAR O DESACTIVAR un elemento del catálogo (nunca se borra, para conservar el historial).
# Solo POST + solo Administrador.
# ¿POR QUÉ ASÍ? Los elementos de catálogo se ACTIVAN o DESACTIVAN, nunca se borran: las OT, asignaciones y auditoría
# antiguas los siguen nombrando y borrarlos rompería el historial. Solo POST (require_POST) porque cambia datos. Un
# contrato con asignaciones vigentes no se desactiva (v2.2).
@require_POST
@solo_roles("Administrador")
def catalogo_activar(request, clave, pk):
    conf = _conf_catalogo(clave)  # Configuración del catálogo
    objeto = get_object_or_404(conf["modelo"], pk=pk)  # Registro (o 404)
    # v2.2: un contrato con asignaciones vigentes no se puede desactivar (sus equipos y operadores quedarían colgando).
    if clave == "contratos" and objeto.activo and objeto.asignaciones.filter(estado="vigente", hasta__gte=timezone.localdate()).exists():
        # Mensaje rojo
        messages.error(request, f"El contrato «{objeto}» tiene asignaciones vigentes: suspéndalas antes de desactivarlo.")
        if request.POST.get("volver") == "ficha":  # v2.3: si se apretó desde la ficha del contrato, vuelve a ella
            return redirect("contrato_detalle", pk=objeto.pk)
        return redirect(f"{reverse('catalogo', args=[clave])}?ver=vigentes")  # Vuelve al catálogo
    with transaction.atomic():  # Todo o nada
        # Invierte el estado.
        objeto.activo = not objeto.activo
        objeto.save(update_fields=["activo"])  # Guarda solo ese campo
        # Si se desactiva un tipo de documento, deja de exigirse: recalcula los equipos afectados.
        if clave == "tipos-documento":
            # Equipos que exigían ese documento recalculan estado
            _recalcular_equipos(Activo.objects.filter(tipo__documentos_exigidos=objeto))
    # Queda en la auditoría.
    auditar(request.user, f"{'Activar' if objeto.activo else 'Desactivar'} {conf['singular']}", objeto)
    texto = f"El {conf['singular']} «{objeto}» quedó {'vigente' if objeto.activo else 'desactivado'}."  # Mensaje
    if clave == "contratos" and not objeto.activo:  # Si se desactivó un contrato...
        texto += " Ya no recibirá nuevas asignaciones."  # ...se explica la consecuencia
    if clave == "tipos-documento" and not objeto.activo:  # Si se desactivó un tipo de documento...
        texto += " Dejó de exigirse en los equipos."  # ...se explica la consecuencia
    messages.success(request, texto)  # Mensaje verde
    # v2.3: si el botón estaba en la ficha del contrato, se vuelve a la ficha (y no a la lista).
    # ¿POR QUÉ ASÍ? Se recibe un valor fijo ('ficha') y no una dirección: así no se puede usar para redirigir fuera.
    if clave == "contratos" and request.POST.get("volver") == "ficha":
        return redirect("contrato_detalle", pk=objeto.pk)
    ver = request.POST.get("ver", "vigentes")  # Filtro que estaba mirando
    # Vuelve al catálogo; solo acepta valores conocidos en 'ver' (no deja pasar cualquier texto).
    return redirect(f"{reverse('catalogo', args=[clave])}?ver={ver if ver in ('vigentes', 'inactivos', 'todos') else 'vigentes'}")


# v2.3: FICHA DEL CONTRATO. Al pinchar un contrato en la lista se ve TODO el contrato en una página propia:
# datos, equipos asignados hoy, personas, historial de asignaciones (qué equipos pasaron por él y cuándo) y las OT
# imputadas con su costo.
# ¿POR QUÉ ASÍ? Una página propia y no una fila que se 'abre' dentro de la tabla: el contrato tiene 4 listas (equipos,
# personas, asignaciones, OT) que no caben en una fila, y una página se puede recargar, imprimir y compartir por
# enlace. La lista de contratos queda corta (número, nombre, totales) y las acciones (Editar, Desactivar) pasan a la
# ficha, que era lo que se cortaba a la derecha de la tabla.
# Alternativa descartada: <details> o un acordeón con JavaScript dentro de la tabla; con varias listas por contrato la
# tabla se vuelve muy larga y en el celular no se puede leer.
# Solo Administrador (igual que el resto de Configuración): incluye costos y personas.
@solo_roles("Administrador")
def contrato_detalle(request, pk):
    contrato = get_object_or_404(Contrato, pk=pk)  # Contrato (o 404)
    hoy = timezone.localdate()  # Hoy (en Chile)
    # Asignaciones del contrato, de la más reciente a la más antigua, con su equipo y quién la creó (2 tablas unidas
    # en la misma consulta con select_related, para no hacer una consulta por fila).
    asignaciones = contrato.asignaciones.select_related("activo", "activo__tipo", "creada_por").order_by("-desde", "-pk")
    # Equipos que están en el contrato HOY: asignación vigente cuyo rango incluye hoy.
    vigentes_hoy = [a for a in asignaciones if a.estado == "vigente" and a.desde <= hoy <= a.hasta]
    # OT imputadas al contrato (el contrato queda fijo al abrir la OT), con sus totales calculados en la base.
    ordenes = contrato.ordenes.select_related("activo", "responsable").con_costos().order_by("-creada")
    # Total real informado y cuántos ítems faltan por costear (para no presentar un total incompleto como final).
    total_real = sum(o.total_real for o in ordenes)
    pendientes = sum(o.items_sin_costo_real for o in ordenes)
    # Personas que trabajan en el contrato (perfil con ese contrato), con su rol.
    personas = User.objects.filter(perfil__contratos=contrato).prefetch_related("groups").order_by("first_name", "last_name")
    return render(request, "core/contrato_detalle.html", {
        "contrato": contrato, "hoy": hoy, "asignaciones": asignaciones, "vigentes_hoy": vigentes_hoy,
        "ordenes": ordenes, "total_real": total_real, "pendientes": pendientes,
        "personas": [(u, rol_de(u)) for u in personas],
    })


# REGISTRAR O EDITAR UN EQUIPO (con su pauta: intervalo y umbral de aviso).
# Solo Administrador.
# ¿POR QUÉ ASÍ? Registrar y editar equipos se hace aquí y no en /admin/: esta pantalla pasa por ActivoForm (patente,
# lectura que no baja, foto y manual validados) y por la auditoría. En v2.2 el /admin/ quedó solo de consulta para
# estos datos.
@solo_roles("Administrador")
def activo_form(request, pk=None):
    """RQ-05 y RQ-06: registrar o editar un equipo con su pauta preventiva, sin pasar por /admin/."""
    # Si viene pk, se edita ese equipo; si no, es nuevo.
    activo = get_object_or_404(Activo, pk=pk) if pk else None
    titulo = f"Editar {activo}" if activo else "Registrar equipo"  # Título de la página
    # ActivoForm (forms.py) valida los datos, la foto y el manual.
    form = ActivoForm(request.POST or None, request.FILES or None, instance=activo)
    if request.method == "POST":  # Si apretó Guardar...
        if form.is_valid():  # ...y está bien...
            # Guarda el equipo y recalcula su estado.
            with transaction.atomic():
                guardado = form.save()  # Guarda
                guardado.recalcular_estado()  # Calcula su estado
            # Queda en la auditoría.
            auditar(request.user, "Editar equipo" if activo else "Registrar equipo", guardado)
            # Mensaje verde
            messages.success(request, f"El equipo {guardado.codigo} se {'actualizó' if activo else 'registró'} correctamente.")
            # ¿Le faltan documentos? Entonces queda 'Bloqueado por documentación'...
            faltan = guardado.documentos_faltantes()
            if faltan:  # Si le falta alguno...
                # ...y se avisa y se lleva al usuario a subirlos.
                messages.warning(request, f"{guardado.codigo} queda «Bloqueado por documentación» hasta que HSEQ apruebe: "
                                          f"{', '.join(faltan)}. Súbalos aquí.")
                return redirect("documentos_activo", pk=guardado.pk)  # Va a subirlos
            return redirect("hoja_vida", pk=guardado.pk)  # Va a la hoja de vida
        # Mensaje rojo
        messages.error(request, "Revise los campos marcados. Lo que escribió se mantiene (vuelva a elegir la foto si la había seleccionado).")
    # Muestra el formulario. v2.3: se envía el catálogo {marca: [modelos]} para que app.js arme el desplegable de
    # modelos según la marca elegida (se inserta con json_script, que lo escapa y evita inyectar código).
    return render(request, "core/activo_form.html", {
        "form": form, "activo": activo, "titulo": titulo,
        "catalogo_modelos": catalogo_vehiculos.MARCAS,
        "anio_patente_nueva": catalogo_vehiculos.ANIO_PRIMERA_NUEVA,
        "anio_ultima_antigua": catalogo_vehiculos.ANIO_ULTIMA_ANTIGUA,
    })


# AUDITORÍA: lista de todo lo que se hizo en el sistema, con filtros y exportación a Excel (CSV).
# Solo Administrador.
# ¿POR QUÉ ASÍ? Exportar a CSV con ';' y no a Excel directo: Excel en español lo abre bien con doble clic y no
# agrega una librería extra al proyecto.
@solo_roles("Administrador")
def auditoria(request):
    """Registro de auditoría: solo se consulta (no se edita ni se borra)."""
    # Formulario de filtros.
    form = AuditoriaFiltroForm(request.GET or None)
    qs = RegistroAuditoria.objects.select_related("usuario")  # Registros con su usuario
    # Aplica cada filtro solo si se llenó: texto, usuario, operación y fechas.
    if form.is_bound and form.is_valid():
        d = form.cleaned_data  # Filtros validados
        if d["q"]:  # Texto a buscar...
            # ...en entidad, detalle u operación
            qs = qs.filter(Q(entidad__icontains=d["q"]) | Q(detalle__icontains=d["q"]) | Q(operacion__icontains=d["q"]))
        if d["usuario"]:  # Por usuario...
            qs = qs.filter(usuario=d["usuario"])  # ...filtra
        if d["operacion"]:  # Por operación...
            qs = qs.filter(operacion=d["operacion"])  # ...filtra
        if d["desde"]:  # Desde...
            qs = qs.filter(fecha__date__gte=d["desde"])  # ...filtra
        if d["hasta"]:  # Hasta...
            qs = qs.filter(fecha__date__lte=d["hasta"])  # ...filtra
    # Si pidió exportar, arma un archivo CSV (se abre en Excel).
    if request.GET.get("formato") == "csv":
        respuesta = HttpResponse(content_type="text/csv; charset=utf-8")  # Respuesta tipo CSV (se abre en Excel)
        # Se descarga con la fecha en el nombre
        respuesta["Content-Disposition"] = f'attachment; filename="auditoria_{timezone.localdate():%Y-%m-%d}.csv"'
        # Marca especial para que Excel muestre bien los acentos.
        respuesta.write("\ufeff")  # para que Excel reconozca los acentos
        escritor = csv.writer(respuesta, delimiter=";")  # Separador ';' (Excel en español)
        # Fila de títulos.
        escritor.writerow(["Fecha", "Usuario", "Operación", "Registro", "Detalle"])
        # Una fila por cada registro.
        for r in qs.iterator():
            # Una fila por registro
            escritor.writerow([timezone.localtime(r.fecha).strftime("%d-%m-%Y %H:%M"),
                               r.usuario.username if r.usuario else "Sistema", r.operacion, r.entidad, r.detalle])
        # Exportar también queda registrado en la auditoría.
        auditar(request.user, "Exportar auditoría", "Registro de auditoría")
        return respuesta  # Entrega el archivo
    # Si no, muestra la página de a 50 registros.
    pagina = Paginator(qs, 50).get_page(request.GET.get("pagina"))
    # Muestra la página
    return render(request, "core/auditoria.html", {"form": form, "registros": pagina, "pagina": pagina,
                                                   "filtrado": any(v for k, v in request.GET.items() if k != "pagina")})


# AYUDA: página con instrucciones de uso.
# Cualquier usuario con sesión.
# ¿POR QUÉ ASÍ? Página estática con login_required: la ayuda describe el funcionamiento interno y no debe quedar
# pública. Se le pasa dias_aviso desde settings para que el texto diga siempre el mismo número que usa el sistema.
@login_required
def ayuda(request):
    return render(request, "core/ayuda.html", {"dias_aviso": settings.DIAS_AVISO_DOCUMENTO})  # Muestra la ayuda


# ---------------------------------------------------------------------------
# API de consulta (RQ-22, RN-05): mismas reglas de autorización que las pantallas
# ---------------------------------------------------------------------------
# Convierte una OT a formato JSON (datos para otra aplicación).
# Los costos SOLO se agregan si con_costos es verdadero: así el operador nunca los recibe.
# ¿POR QUÉ ASÍ? Los costos se agregan SOLO si con_costos es verdadero: el operador nunca los recibe, ni en pantalla ni
# por la API (RN-05). Las fechas van en formato ISO (2026-12-02) porque es el estándar que entiende cualquier otra
# aplicación.
def _ot_json(ot, con_costos):
    # Datos básicos de la OT
    datos = {"numero": ot.numero, "tipo": ot.tipo, "estado": ot.estado,
             "fecha_inicio": ot.fecha_inicio.isoformat() if ot.fecha_inicio else None,
             "fecha_termino": ot.fecha_termino.isoformat() if ot.fecha_termino else None}
    if con_costos:  # Si su rol ve costos...
        c = ot.costos_por_categoria()  # Costos por categoría
        # ...se agregan
        datos.update({"costo_estimado": ot.costo_estimado, "costo_total": c["total"], "costo_incompleto": c["total"] is None,
                      "items": [{"descripcion": i.descripcion, "categoria": i.categoria, "costo_previsto": i.costo_previsto,
                                 "costo_real": i.costo_real} for i in ot.items.all()]})
    return datos  # Datos


# ¿POR QUÉ ASÍ? API JSON además de las páginas HTML: deja la puerta abierta a una app móvil u otro sistema sin
# cambiar la lógica (misma base, mismos permisos). Las páginas se generan en el servidor para que funcionen en celulares simples.
# API: lista de equipos en JSON. Mismas reglas que las pantallas: solo los equipos visibles para el usuario.
# Guardias: sesión + permiso para ver equipos.
@login_required
@permission_required("core.view_activo", raise_exception=True)
def api_activos(request):
    # Datos de cada equipo
    datos = [{"id": a.pk, "codigo": a.codigo, "nombre": a.nombre, "tipo": a.tipo.nombre, "estado": a.estado,
              "estado_texto": a.get_estado_display(), "contrato": a.contrato.denominacion if a.contrato else None}
             for a in activos_visibles(request.user).select_related("tipo", "contrato")]
    # CONCEPTO · JsonResponse: responde datos en formato JSON (para otro programa o una app), no una página HTML.
    return JsonResponse({"activos": datos})  # Respuesta JSON


# API: un equipo en JSON con sus OT.
# Guardias: sesión + permiso para ver equipos.
# ¿POR QUÉ ASÍ? La API usa las MISMAS reglas que la pantalla (activos_visibles + permiso de costos): una API que se
# salta las reglas sería una puerta trasera. Se limita a 20 OT para que la respuesta sea liviana. Se usa JsonResponse
# de Django y no Django REST Framework porque son 2 consultas de solo lectura.
@login_required
@permission_required("core.view_activo", raise_exception=True)
def api_activo(request, pk):
    # Si el equipo no es visible para el usuario, 404 (igual que en la pantalla).
    activo = get_object_or_404(activos_visibles(request.user).select_related("tipo"), pk=pk)
    # ¿Puede ver costos? Si no (operador), las OT van sin costos.
    con_costos = request.user.has_perm("core.view_itemot")
    # Respuesta JSON
    return JsonResponse({
        "id": activo.pk, "codigo": activo.codigo, "estado": activo.estado, "estado_texto": activo.get_estado_display(),
        "lectura_actual": activo.lectura_actual, "unidad": activo.unidad,
        "ordenes": [_ot_json(o, con_costos) for o in activo.ordenes.all()[:20]],
    })


# API: una OT en JSON, con o sin costos según el permiso.
# Guardias: sesión + permiso para ver OT.
# ¿POR QUÉ ASÍ? Igual que api_activo: el permiso view_itemot decide si la OT va con costos. Se reutiliza _ot_json para
# que la pantalla y la API no puedan quedar con reglas distintas.
@login_required
@permission_required("core.view_ordentrabajo", raise_exception=True)
def api_ot(request, pk):
    ot = get_object_or_404(OrdenTrabajo, pk=pk)  # OT (o 404)
    return JsonResponse(_ot_json(ot, request.user.has_perm("core.view_itemot")))  # JSON (con costos solo si su rol los ve)


# ---------------------------------------------------------------------------
# Mensajes y errores
# ---------------------------------------------------------------------------
# Página que muestra los 4 tipos de mensaje del sistema (verde, azul, amarillo, rojo), como catálogo de diseño.
# Guardias: sesión + permiso para ver la auditoría.
# ¿POR QUÉ ASÍ? Página de muestra de los 4 tipos de mensaje (verde, azul, amarillo, rojo) para revisar el diseño en un
# solo lugar. Se protege con el permiso de auditoría para que no la vea cualquier usuario.
@login_required
@permission_required("core.view_registroauditoria", raise_exception=True)
def catalogo_mensajes(request):
    messages.success(request, "La lectura de 9.620 km de CM-01 se registró correctamente.")  # Ejemplo verde
    # Ejemplo azul
    messages.info(request, "Tienes 2 registros pendientes de sincronizar. Se enviarán al recuperar la conexión.")
    # Ejemplo amarillo
    messages.warning(request, "CM-01 alcanzó el umbral de aviso (9.500 km). Programe la mantención de 10.000 km.")
    # Ejemplo rojo
    messages.error(request, "La lectura ingresada (9.300 km) es menor que la vigente (9.410 km). Revise el valor o agregue una justificación.")
    return render(request, "core/mensajes.html")  # Página de muestra


# Página 403 'Acceso denegado' (Django la usa cuando se lanza PermissionDenied).
# ¿POR QUÉ ASÍ? Página 403 propia (handler403 en emse/urls.py): explica en palabras simples qué pasó y ofrece volver
# al panel, en vez de la página en blanco de Django. Se devuelve status=403 para que el navegador y las pruebas sepan
# que fue un acceso denegado.
def acceso_denegado(request, exception=None):
    return render(request, "core/403.html", status=403)  # Página 403 propia con código 403


# ---------------------------------------------------------------------------
# Archivos privados con enlace temporal (RN-05, RN-06)
# ---------------------------------------------------------------------------
# PROXY DE PROTECCIÓN, parte 2: revisa que el usuario pueda ver el registro DUEÑO del archivo.
# No basta con tener el enlace: por ejemplo, una foto de un reporte solo la ve quien puede ver ese equipo.
# ¿POR QUÉ ASÍ? Segunda capa del Proxy de protección: además del enlace firmado, se revisa que el usuario pueda ver el
# registro DUEÑO del archivo (la lectura, la OT, el documento). Si el enlace se filtra, alguien de otro contrato igual
# recibe 403. Se decide por la primera carpeta de la ruta porque cada tipo de archivo se guarda en su propia carpeta.
def _autorizar_archivo(usuario, ruta):
    """Verifica que el usuario pueda ver el objeto dueño del archivo (no solo la carpeta)."""
    # Primera carpeta de la ruta: dice de qué tipo de archivo se trata.
    carpeta = ruta.split("/", 1)[0]
    # Equipos que el usuario puede ver.
    visibles = activos_visibles(usuario)
    # Foto de un reporte: existe, tiene permiso de ver lecturas y el equipo es visible para él.
    if carpeta == "reportes":
        # Foto del reporte dueña del archivo
        foto = FotoLectura.objects.filter(imagen=ruta).select_related("lectura").first()
        # Permiso + el equipo debe ser de su contrato
        return bool(foto) and usuario.has_perm("core.view_lectura") and visibles.filter(pk=foto.lectura.activo_id).exists()
    # Foto de evidencia de una OT: lo mismo con las OT.
    if carpeta == "evidencias":
        ev = EvidenciaOT.objects.filter(imagen=ruta).select_related("orden").first()  # Evidencia dueña del archivo
        # Permiso + equipo de su contrato
        return bool(ev) and usuario.has_perm("core.view_ordentrabajo") and visibles.filter(pk=ev.orden.activo_id).exists()
    # Documento de un equipo: permiso para ver documentos.
    if carpeta == "documentos":
        doc = DocumentoEquipo.objects.filter(archivo=ruta).first()  # Documento dueño del archivo
        return bool(doc) and usuario.has_perm("core.view_documentoequipo")  # Permiso
    # Foto del equipo o manual: permiso para ver equipos y que el equipo sea visible.
    if carpeta == "activos":
        # Foto del equipo: permiso + equipo visible
        return usuario.has_perm("core.view_activo") and visibles.filter(foto=ruta).exists()
    if carpeta == "manuales":  # Manual...
        return usuario.has_perm("core.view_activo") and visibles.filter(manual=ruta).exists()  # ...permiso + equipo visible
    # Cualquier otra carpeta: no se entrega.
    return False


# ¿POR QUÉ ASÍ? Patrón Proxy: las fotos y PDF no se sirven directo desde /media/; pasan por esta vista, que revisa
# el enlace firmado y el permiso del usuario. Así un operador no puede abrir documentos de otro contrato adivinando la URL.
# PROXY DE PROTECCIÓN, parte 1: las fotos y documentos NUNCA se sirven directo, siempre pasan por aquí.
# Sesión iniciada.
@login_required
def archivo_privado(request, token):
    try:  # Intenta verificar
        # verificar() (archivos.py) revisa la firma del enlace, que sea de este usuario y que no haya vencido.
        ruta = verificar(token, request.user)
    # Enlace vencido (más de 10 minutos): página 'el enlace venció'.
    except signing.SignatureExpired:
        return render(request, "core/enlace_vencido.html", status=410)  # 410 = ya no existe
    # Enlace falso, modificado o de otra persona: 403.
    except (signing.BadSignature, PermissionError):
        raise PermissionDenied  # 403
    # Revisa el permiso sobre el registro dueño del archivo (función de arriba).
    if not _autorizar_archivo(request.user, ruta):
        raise PermissionDenied  # 403
    # Carpeta segura donde están los archivos (media/).
    base = Path(settings.MEDIA_ROOT).resolve()
    # Ruta completa del archivo pedido.
    destino = (base / ruta).resolve()
    # Si la ruta intenta salirse de la carpeta (ej. '../../settings.py') o no existe: 404.
    if base not in destino.parents or not destino.is_file():
        raise Http404  # 404
    # Tipo de archivo (imagen, PDF...) según su extensión.
    tipo, _ = mimetypes.guess_type(destino.name)
    # Entrega el archivo.
    respuesta = FileResponse(open(destino, "rb"), content_type=tipo or "application/octet-stream")
    # Le dice al navegador que no adivine el tipo de archivo (evita que un archivo se ejecute como página).
    respuesta["X-Content-Type-Options"] = "nosniff"
    # Que no quede guardado en la caché del navegador.
    respuesta["Cache-Control"] = "private, no-store"
    return respuesta  # Entrega

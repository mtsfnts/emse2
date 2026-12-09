"""Administrador técnico de Django (solo soporte). El personal configura todo desde la propia aplicación
(menú «Configuración»), y el ingreso es siempre por la pantalla de inicio de sesión de SIGA EMSE."""
from django.contrib import admin  # El admin técnico de Django
from django.contrib.auth.views import redirect_to_login  # Lleva al login de SIGA conservando a dónde quería ir
from django.core.exceptions import PermissionDenied  # Error 403 (sin permiso)
from django.shortcuts import redirect  # Redirigir a otra página
from django.urls import reverse  # URL a partir del nombre de la ruta
# Revisa que una URL de destino sea de este mismo sitio (evita redirección abierta)
from django.utils.http import url_has_allowed_host_and_scheme

# Formularios con las MISMAS validaciones que la aplicación
from .forms import ActivoForm, ContratoForm, TipoDocumentoForm, TipoEquipoForm
# Tablas que se muestran en el admin
from .models import (
    Activo, AprobacionCosto, Asignacion, Aviso, Contrato, DocumentoEquipo, EvidenciaOT, FotoLectura, ItemOT,
    Lectura, OrdenTrabajo, PerfilUsuario, RegistroAuditoria, TipoDocumento, TipoEquipo,
)

admin.site.site_header = "SIGA EMSE · Administración"  # Título de la página del admin
admin.site.site_title = "SIGA EMSE"  # Título de la pestaña
admin.site.index_title = "Configuración del sistema"  # Título de la portada
admin.site.site_url = "/"  # Enlace 'Ver sitio'


# ¿POR QUÉ ASÍ? El admin técnico NO tiene un login propio: se reemplaza por el de SIGA para que haya UNA sola puerta
# de entrada, con el mismo bloqueo por intentos fallidos. Antes de redirigir se revisa que 'next' sea de este sitio:
# sin esa revisión, un enlace falso podría mandar al usuario a una página externa después de entrar (redirección
# abierta).
def _ingreso_por_siga(request, extra_context=None):
    """El administrador de Django no tiene pantalla de ingreso propia: se usa la de SIGA EMSE."""
    destino = request.GET.get("next", "")  # A dónde quería ir
    # Si el destino es de otro sitio...
    if not url_has_allowed_host_and_scheme(destino, {request.get_host()}, request.is_secure()):
        destino = reverse("admin:index")  # ...se reemplaza por la portada del admin
    if request.user.is_authenticated:  # Si ya inició sesión...
        if admin.site.has_permission(request):  # ...y tiene acceso al admin...
            return redirect(destino)  # ...pasa directo
        raise PermissionDenied  # sesión iniciada, pero la cuenta no es de soporte técnico
    return redirect_to_login(destino, reverse("login"))  # Si no, al login de SIGA (uno solo para todo el sistema)


admin.site.login = _ingreso_por_siga  # El login del admin usa el de SIGA (mismo bloqueo por intentos)


# ¿POR QUÉ ASÍ? Clase base reutilizable (herencia) para contratos y tipos: ninguno se borra y el campo 'activo' queda
# de solo lectura, porque activar/desactivar se hace desde la aplicación, que revisa las asignaciones vigentes (v2.2).
class DesactivableAdmin(admin.ModelAdmin):
    """Contratos y tipos no se borran (se conserva el historial). v2.2: activar o desactivar se hace desde la
    aplicación (Configuración), que revisa por ejemplo que un contrato no tenga asignaciones vigentes."""

    readonly_fields = ["activo"]  # 'activo' no se edita aquí: se activa/desactiva desde la aplicación

    # ¿POR QUÉ ASÍ? Devolver False quita el botón 'Eliminar' y bloquea el borrado aunque se escriba la URL a mano:
    # borrar un contrato rompería OT y asignaciones históricas.
    def has_delete_permission(self, request, obj=None):  # Nunca se borra (se desactiva)
        return False  # No


# ¿POR QUÉ ASÍ? El admin de Django guarda directo en la base, sin pasar por las reglas de las vistas (15 %, lecturas,
# roles). Por eso los datos de la operación se ven pero no se editan aquí: todo cambio va por la aplicación (v2.2).
class SoloConsultaAdmin(admin.ModelAdmin):
    """v2.2: los datos de la operación (OT, lecturas, documentos, aprobaciones...) solo se CONSULTAN en el admin
    técnico. Se crean y modifican desde las pantallas de SIGA EMSE, que aplican todas las reglas del negocio
    (15 %, revisión HSEQ, lectura que no baja, roles). Así el admin no sirve para saltarse esas reglas."""

    # ¿POR QUÉ ASÍ? Sin agregar: los datos de la operación se crean solo desde SIGA, que aplica las reglas del
    # negocio.
    def has_add_permission(self, request):  # Sin botón 'Agregar'
        return False  # No

    # ¿POR QUÉ ASÍ? Sin editar: cambiar una OT o una lectura aquí se saltaría la regla del 15 %, la revisión HSEQ y la
    # lectura que no baja (defecto crítico corregido en la v2.2).
    def has_change_permission(self, request, obj=None):  # Sin editar
        return False  # No

    # ¿POR QUÉ ASÍ? Sin borrar: se perdería el historial de la operación.
    def has_delete_permission(self, request, obj=None):  # Sin borrar
        return False  # No


# ¿POR QUÉ ASÍ? form = ContratoForm: el admin usa EXACTAMENTE el mismo formulario y validaciones que la pantalla de
# Configuración, para que no haya dos reglas distintas para el mismo dato.
@admin.register(Contrato)
class ContratoAdmin(DesactivableAdmin):  # Admin de contratos
    form = ContratoForm  # v2.2: mismas validaciones que la pantalla de Configuración
    list_display = ["numero", "denominacion", "activo"]  # Columnas de la lista
    list_filter = ["activo"]  # Filtro lateral
    search_fields = ["numero", "denominacion"]  # Buscador


# ¿POR QUÉ ASÍ? Mismo formulario que la aplicación (TipoDocumentoForm): nombre único sin importar mayúsculas.
@admin.register(TipoDocumento)
class TipoDocumentoAdmin(DesactivableAdmin):  # Admin de tipos de documento
    form = TipoDocumentoForm  # v2.2
    list_display = ["nombre", "activo"]  # Columnas
    list_filter = ["activo"]  # Filtro


# ¿POR QUÉ ASÍ? Mismo formulario que la aplicación. filter_horizontal muestra dos listas (disponibles / elegidos), más
# fácil que mantener apretado Ctrl para elegir varios documentos.
@admin.register(TipoEquipo)
class TipoEquipoAdmin(DesactivableAdmin):  # Admin de tipos de equipo
    form = TipoEquipoForm  # v2.2
    list_display = ["nombre", "documentos", "activo"]  # Columnas
    list_filter = ["activo"]  # Filtro
    filter_horizontal = ["documentos_exigidos"]  # Selector de dos listas para documentos exigidos

    # ¿POR QUÉ ASÍ? Columna calculada para ver de un vistazo qué documentos exige cada tipo sin entrar a cada uno.
    @admin.display(description="Documentos exigidos")
    def documentos(self, obj):  # Columna calculada: documentos exigidos
        # Nombres separados por coma, o raya si no hay
        return ", ".join(d.nombre for d in obj.documentos_exigidos.all()) or "—"


# ¿POR QUÉ ASÍ? El perfil (RUT y contratos) sí se puede consultar y ajustar aquí como apoyo técnico; la creación
# normal de cuentas se hace desde la pantalla Usuarios de SIGA.
@admin.register(PerfilUsuario)
class PerfilUsuarioAdmin(admin.ModelAdmin):  # Admin de perfiles (RUT y contratos)
    list_display = ["usuario", "rut", "lista_contratos"]  # Columnas
    list_filter = ["contratos"]  # Filtro por contrato
    filter_horizontal = ["contratos"]  # Selector de dos listas

    # ¿POR QUÉ ASÍ? Columna calculada con los contratos de cada persona, para revisar rápido a quién ve cada operador.
    @admin.display(description="Contratos")
    def lista_contratos(self, obj):  # Columna calculada: contratos
        return ", ".join(c.denominacion for c in obj.contratos.all()) or "—"  # Nombres separados por coma


# ¿POR QUÉ ASÍ? Subclase vacía de ActivoForm: el admin hereda las mismas validaciones (patente, lectura que no baja,
# foto y manual) y, si algún día el admin necesita algo distinto, se agrega aquí sin tocar el formulario de la
# aplicación.
class ActivoAdminForm(ActivoForm):
    """Mismo formulario y validaciones que la pantalla «Registrar equipo» de la aplicación."""


# ¿POR QUÉ ASÍ? Contrato y estado son de solo lectura porque los calcula el sistema (asignaciones, OT, documentos):
# editarlos a mano podría desbloquear un equipo sin documentos. Los campos se agrupan en secciones (fieldsets) como en
# la pantalla de la aplicación.
@admin.register(Activo)
class ActivoAdmin(admin.ModelAdmin):  # Admin de equipos
    form = ActivoAdminForm  # Mismo formulario y validaciones que la aplicación
    # Columnas
    list_display = ["codigo", "nombre", "tipo", "marca", "modelo", "anio", "unidad", "contrato", "estado", "lectura_actual"]
    list_filter = ["estado", "tipo", "unidad", "contrato"]  # Filtros
    search_fields = ["codigo", "nombre"]  # Buscador
    readonly_fields = ["contrato", "estado"]  # Contrato y estado se calculan solos: no se editan

    # ¿POR QUÉ ASÍ? Un equipo nunca se borra: tiene lecturas, OT y costos asociados. Se da de baja (estado 'baja').
    def has_delete_permission(self, request, obj=None):  # Un equipo nunca se borra (tiene historial)
        return False  # v2.2: un equipo no se borra (tiene historial); se da de baja
    # Agrupa los campos en secciones
    fieldsets = [
        ("Identificación", {"fields": ["codigo", "nombre", "tipo", "marca", "modelo", "anio", "numero_serie", "combustible", "foto"]}),
        ("Pauta preventiva", {"fields": ["unidad", "intervalo", "umbral_aviso", "ultima_mantencion_en", "lectura_actual"],
                              "description": "Ejemplo: 10.000 km con aviso a 9.500 km, o 250 h con aviso a 200 h."}),
        ("Operación", {"fields": ["faena", "contrato", "estado", "manual", "version_manual"]}),
    ]


# ¿POR QUÉ ASÍ? Los ítems se muestran DENTRO de la OT (inline) para consultarlos juntos, pero en modo solo lectura:
# los costos se registran desde la OT en SIGA.
class ItemInline(admin.TabularInline):  # Repuestos dentro de la OT (solo lectura)
    model = ItemOT  # Tabla
    extra = 0  # Sin filas vacías extra

    # ¿POR QUÉ ASÍ? Sin agregar ítems desde el admin.
    def has_add_permission(self, request, obj=None):  # No agregar
        return False  # No

    # ¿POR QUÉ ASÍ? Sin editar ítems desde el admin (los costos afectan la regla del 15 %).
    def has_change_permission(self, request, obj=None):  # No editar
        return False  # No

    # ¿POR QUÉ ASÍ? Sin borrar ítems desde el admin.
    def has_delete_permission(self, request, obj=None):  # No borrar
        return False  # No


# ¿POR QUÉ ASÍ? Hereda SoloConsultaAdmin: la OT solo se consulta aquí; se crea, edita y cierra en SIGA con todas sus
# validaciones.
@admin.register(OrdenTrabajo)
class OrdenTrabajoAdmin(SoloConsultaAdmin):  # OT: solo consulta
    list_display = ["numero", "activo", "contrato", "tipo", "estado", "responsable", "fecha_inicio"]  # Columnas
    list_filter = ["estado", "tipo", "contrato"]  # Filtros
    inlines = [ItemInline]  # Muestra sus repuestos


# ¿POR QUÉ ASÍ? Fotos dentro del reporte, solo lectura, igual que los ítems de la OT.
class FotoInline(admin.TabularInline):  # Fotos dentro del reporte (solo lectura)
    model = FotoLectura  # Tabla
    extra = 0  # Sin filas extra

    # ¿POR QUÉ ASÍ? Sin agregar fotos desde el admin.
    def has_add_permission(self, request, obj=None):  # No agregar
        return False  # No

    # ¿POR QUÉ ASÍ? Sin editar fotos desde el admin.
    def has_change_permission(self, request, obj=None):  # No editar
        return False  # No

    # ¿POR QUÉ ASÍ? Sin borrar fotos desde el admin (son evidencia del estado del equipo).
    def has_delete_permission(self, request, obj=None):  # No borrar
        return False  # No


# ¿POR QUÉ ASÍ? Lecturas solo de consulta: modificarlas aquí permitiría bajar el kilometraje y esconder una
# mantención.
@admin.register(Lectura)
class LecturaAdmin(SoloConsultaAdmin):  # Lecturas: solo consulta
    list_display = ["activo", "valor", "condicion", "autor", "fecha"]  # Columnas
    inlines = [FotoInline]  # Muestra sus fotos


# ¿POR QUÉ ASÍ? Asignaciones solo de consulta: la pantalla Asignaciones revisa documentos, OT abiertas y solapes.
@admin.register(Asignacion)
class AsignacionAdmin(SoloConsultaAdmin):  # se crean desde la pantalla «Asignaciones», que aplica todas las reglas
    list_display = ["activo", "contrato", "desde", "hasta", "estado"]  # Columnas
    list_filter = ["estado", "contrato"]  # Filtros


# ¿POR QUÉ ASÍ? Documentos solo de consulta: aprobarlos aquí se saltaría la revisión de HSEQ.
@admin.register(DocumentoEquipo)
class DocumentoEquipoAdmin(SoloConsultaAdmin):  # se suben y revisan (HSEQ) desde la aplicación
    list_display = ["activo", "tipo", "fecha_emision", "fecha_vencimiento", "estado"]  # Columnas
    list_filter = ["estado", "tipo"]  # Filtros


admin.site.register(EvidenciaOT, SoloConsultaAdmin)  # Evidencias: solo consulta
admin.site.register(AprobacionCosto, SoloConsultaAdmin)  # v2.2: solo se aprueban desde la aplicación (Administrador)
admin.site.register(Aviso, SoloConsultaAdmin)  # Avisos: solo consulta


# ¿POR QUÉ ASÍ? La auditoría se registra sola desde el código y aquí solo se lee. Si se pudiera editar o borrar,
# dejaría de servir como prueba de quién hizo qué.
@admin.register(RegistroAuditoria)
class RegistroAuditoriaAdmin(admin.ModelAdmin):
    """La auditoría solo se consulta: no se puede crear, editar ni borrar desde el admin."""

    list_display = ["fecha", "usuario", "operacion", "entidad", "detalle"]  # Columnas
    list_filter = ["operacion", "usuario"]  # Filtros

    # ¿POR QUÉ ASÍ? La auditoría no se crea a mano.
    def has_add_permission(self, request):  # La auditoría no se puede crear a mano
        return False  # No

    # ¿POR QUÉ ASÍ? La auditoría no se modifica.
    def has_change_permission(self, request, obj=None):  # ...ni modificar
        return False  # No

    # ¿POR QUÉ ASÍ? La auditoría no se borra (perdería su valor como registro).
    def has_delete_permission(self, request, obj=None):  # ...ni borrar (perdería su valor como registro)
        return False  # No

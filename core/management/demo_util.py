"""Utilidades para cargar datos de demostración FICTICIOS (RUT sintéticos, códigos inventados, correos de prueba)."""
import io  # Para crear archivos en memoria
from datetime import timedelta  # Diferencias de días

from django.contrib.auth.models import Group, Permission  # Roles (grupos) y permisos
from django.core.files.base import ContentFile  # Archivo en memoria para guardar
from django.utils import timezone  # Fecha de hoy
from PIL import Image  # Pillow: crear imágenes

from core.models import DocumentoEquipo, TipoDocumento, TipoEquipo  # Tablas que se llenan

# Tipos de documento que existen
DOCUMENTOS = ["Revisión técnica", "Permiso de circulación", "SOAP", "Certificación de izaje"]
CIRCULACION = ["Revisión técnica", "Permiso de circulación", "SOAP"]  # Los que exigen los vehículos que circulan
# Tipo de equipo -> documentos que exige
TIPOS = {
    "Camioneta": CIRCULACION,
    "Bus": CIRCULACION,
    "Minibús": CIRCULACION,
    "Camión": CIRCULACION,
    "Camión de vacío": CIRCULACION,
    "Camión pluma": CIRCULACION + ["Certificación de izaje"],
    "Grúa": CIRCULACION + ["Certificación de izaje"],
    "Grúa horquilla": ["Certificación de izaje"],
}

# Rol -> permisos (None = todos menos cerrar OT)
ROLES = {
    "Operador": ["add_lectura", "view_lectura", "view_activo"],
    "Mantenimiento": [
        "view_activo", "change_activo", "add_lectura", "view_lectura",
        "add_ordentrabajo", "change_ordentrabajo", "view_ordentrabajo", "cerrar_ordentrabajo",
        "add_itemot", "change_itemot", "delete_itemot", "view_itemot", "view_documentoequipo", "view_asignacion",
    ],
    # Bodega registra ítems y costos reales, pero no cierra la OT
    "Bodega": ["view_activo", "view_ordentrabajo", "change_ordentrabajo", "add_itemot", "change_itemot", "view_itemot"],
    # HSEQ: prevención de riesgos y calidad. Revisa documentos; no ve costos ni OT
    "HSEQ": ["view_activo", "view_documentoequipo", "revisar_documentoequipo"],
    # Administración: todo lo de la app salvo cerrar OT (solo Mantenimiento cierra, RQ-21)
    "Administrador": None,
}


# ¿POR QUÉ ASÍ? Los roles se crean por código (grupos de Django con sus permisos) y no a mano en el admin: así
# cualquier integrante del equipo o el profesor obtiene exactamente los mismos permisos al instalar. El permiso de
# cerrar OT se excluye explícitamente del rol con 'todos los permisos', porque es solo de Mantenimiento.
def crear_roles():  # Crea los roles
    for nombre, codenames in ROLES.items():  # Por cada rol...
        grupo, _ = Group.objects.get_or_create(name=nombre)  # ...crea el grupo si no existe
        perms = Permission.objects.filter(content_type__app_label="core")  # Permisos de la app
        if codenames is None:  # Si es None...
            perms = perms.exclude(codename="cerrar_ordentrabajo")  # ...todos menos cerrar OT (eso es solo de Mantenimiento)
        else:
            perms = perms.filter(codename__in=codenames)  # Si no, solo los de la lista
        grupo.permissions.set(perms)  # Asigna los permisos al rol


# ¿POR QUÉ ASÍ? get_or_create + set(): crea los tipos si no existen y deja los documentos exigidos exactamente como en
# la lista, aunque el comando se corra varias veces.
def crear_tipos():  # Crea tipos
    docs = {n: TipoDocumento.objects.get_or_create(nombre=n)[0] for n in DOCUMENTOS}  # Tipos de documento
    tipos = {}  # Tipos de equipo
    for nombre, exigidos in TIPOS.items():  # Por cada tipo de equipo...
        tipo, _ = TipoEquipo.objects.get_or_create(nombre=nombre)  # ...lo crea
        tipo.documentos_exigidos.set([docs[d] for d in exigidos])  # ...con sus documentos exigidos
        tipos[nombre] = tipo  # Lo recuerda
    return tipos, docs  # Devuelve ambos


# ¿POR QUÉ ASÍ? PDF mínimo escrito a mano (texto con la estructura PDF) para no depender de una librería extra solo
# para la demo. Empieza con '%PDF' para que pase la revisión de 'firma' real del archivo.
def pdf_ficticio(titulo):  # PDF mínimo válido con un título
    # Texto del PDF
    contenido = (
        "%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        "3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 120]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj\n"
        f"4 0 obj<</Length 60>>stream\nBT /F1 12 Tf 20 60 Td (DOCUMENTO FICTICIO - {titulo[:20]}) Tj ET\nendstream endobj\n"
        "5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"
    )
    return ContentFile(contenido.encode("latin-1", "replace"))  # Lo devuelve como archivo


# ¿POR QUÉ ASÍ? Imagen generada con Pillow (ya se usa para validar fotos) en memoria: no se necesitan archivos de
# imagen en el repositorio para cargar la demo.
def foto_ficticia(color=(23, 50, 77)):  # Foto ficticia de un color
    buf = io.BytesIO()  # Memoria
    Image.new("RGB", (160, 120), color).save(buf, "PNG")  # Imagen PNG 160x120
    return ContentFile(buf.getvalue())  # La devuelve como archivo


# ¿POR QUÉ ASÍ? Crea los documentos exigidos ya aprobados y vigentes para que los equipos de la demo partan
# 'Disponibles'. El parámetro 'excepto' permite dejar a propósito un equipo sin un documento para mostrar el bloqueo
# en la presentación.
def documentos_al_dia(activo, usuario, revisor, vence_en_dias=165, excepto=()):
    """Carga los documentos exigidos del tipo del equipo, aprobados y vigentes."""
    hoy = timezone.localdate()  # Hoy
    for tipo_doc in activo.tipo.documentos_exigidos.all():  # Por cada documento exigido...
        if tipo_doc.nombre in excepto:  # Si es una excepción...
            continue  # ...se salta
        # Documento emitido hace 200 días
        doc = DocumentoEquipo(activo=activo, tipo=tipo_doc, fecha_emision=hoy - timedelta(days=200),
                              fecha_vencimiento=hoy + timedelta(days=vence_en_dias), estado="aprobado",
                              motivo="Documento legible y vigente.", subido_por=usuario, revisado_por=revisor,
                              revisado_en=timezone.now())
        doc.archivo.save(f"{activo.codigo}-{tipo_doc.pk}.pdf", pdf_ficticio(tipo_doc.nombre), save=False)  # Archivo ficticio
        doc.save()  # Guarda

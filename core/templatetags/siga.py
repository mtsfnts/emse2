from django import template  # Herramientas para crear etiquetas y filtros de plantilla
# mark_safe: marca un HTML como seguro (solo para íconos fijos del propio código)
from django.utils.safestring import mark_safe

from ..archivos import firmar  # Firma enlaces a archivos privados (Proxy)
from ..rut import formatear_rut  # Da formato al RUT con puntos

register = template.Library()  # Registro donde se inscriben los filtros y etiquetas de este archivo


# ¿POR QUÉ ASÍ? Etiqueta propia para crear enlaces firmados desde la plantilla: el enlace se arma para el usuario que
# está mirando la página (context['request'].user). Nunca se usa la URL directa del archivo (/media/...), que sería
# pública.
@register.simple_tag(takes_context=True)
def enlace_archivo(context, archivo):
    """Enlace temporal y personal a un archivo subido (RN-06). Uso: {% enlace_archivo foto.imagen %}"""
    if not archivo:  # Si no hay archivo...
        return ""  # ...no hay enlace
    return firmar(archivo.name, context["request"].user)  # Enlace firmado para el usuario que está mirando la página


# v2.3: filtro |dias_entre: días que dura un período contando ambos extremos ({{ desde|dias_entre:hasta }}).
# ¿POR QUÉ ASÍ? Un filtro pequeño reutilizable en vez de calcular los días en cada vista; +1 porque una asignación del
# 1 al 1 de diciembre dura 1 día, no 0. Si falta una fecha devuelve '—' en vez de fallar.
@register.filter
def dias_entre(desde, hasta):
    if not desde or not hasta:  # Falta una fecha
        return "—"
    return (hasta - desde).days + 1  # Días, contando el primero y el último


# ¿POR QUÉ ASÍ? Filtro |pesos propio para mostrar montos en formato chileno ($12.500) en todas las plantillas igual.
# Si no hay valor muestra '—' en vez de '$0', porque 'sin costo informado' no es lo mismo que 'costo cero'.
@register.filter
def pesos(valor):  # Filtro |pesos: 12500 -> $12.500
    if valor is None or valor == "":  # Si no hay valor...
        return "—"  # ...muestra una raya
    return "$" + f"{int(valor):,}".replace(",", ".")  # Miles con punto, formato chileno


# ¿POR QUÉ ASÍ? Filtro |miles para km y horas (9.620). Mismo criterio: raya si no hay dato.
@register.filter
def miles(valor):  # Filtro |miles: 9620 -> 9.620
    if valor is None or valor == "":  # Sin valor...
        return "—"  # ...raya
    return f"{int(valor):,}".replace(",", ".")  # Miles con punto


# ¿POR QUÉ ASÍ? Filtro |rut que reutiliza formatear_rut de rut.py: una sola regla para mostrar el RUT en todo el
# sistema.
@register.filter
def rut(valor):  # Filtro |rut: 12345678-5 -> 12.345.678-5
    return formatear_rut(valor)  # Usa la función de rut.py


# Ícono que acompaña a cada estado (no se depende solo del color: accesibilidad)
ICONOS_ESTADO = {
    "disponible": "✓", "cerrada": "✓", "aprobado": "✓", "aprobada": "✓", "vigente": "✓",
    "mantencion": "⚙", "ejecucion": "⚙", "abierta": "○",
    "detenido": "⏸", "espera": "⏸", "pendiente": "…",
    "bloqueado": "⛔", "rechazado": "✕", "suspendida": "✕",
    "observado": "!", "observada": "!", "baja": "–",
}


# ¿POR QUÉ ASÍ? Inclusion tag: el estado se dibuja siempre con ícono + texto + color desde UNA plantilla
# (_estado.html). No se depende solo del color (RN-03, accesibilidad: personas daltónicas o pantallas al sol).
@register.inclusion_tag("core/_estado.html")
def estado(clave, texto):
    """RN-03: el estado se muestra con ícono y texto, no solo con color."""
    # Datos para dibujar la etiqueta de estado
    return {"clave": clave, "texto": texto, "icono": ICONOS_ESTADO.get(clave, "•")}


# Íconos de línea simples (SVG propio) para que el menú y los accesos se reconozcan de un vistazo.
ICONOS = {
    "inicio": '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/>',
    "reporte": '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 3h6v3H9zM9 11h6M9 15h4"/>',
    "ot": '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.6 2.6-2.4-.6-.6-2.4z"/>',
    "equipos": '<rect x="1" y="6" width="14" height="10" rx="1"/><path d="M15 9h4l3 3v4h-7"/><circle cx="6" cy="18" r="2"/><circle cx="18" cy="18" r="2"/>',
    "flota": '<circle cx="11" cy="11" r="7"/><path d="M21 21l-5-5"/>',
    "asignaciones": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    "estrella": '<path d="M12 3l2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3 6.4 20.2l1.1-6.2L3 9.6l6.2-.9z"/>',  # v2.3: importante
    "avisos": '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 8 3 8H3s3-1 3-8"/><path d="M10 20a2 2 0 0 0 4 0"/>',
    "usuarios": '<circle cx="9" cy="8" r="4"/><path d="M2 21c0-4 3-6 7-6s7 2 7 6"/><path d="M17 4a4 4 0 0 1 0 8M22 21c0-3-2-5-4-5.5"/>',
    "contratos": '<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M9 7V4h6v3M3 13h18"/>',
    "tipos": '<path d="M3 3h8v8H3zM13 3h8v8h-8zM3 13h8v8H3zM13 13h8v8h-8z"/>',
    "documento": '<path d="M14 3H6v18h12V7z"/><path d="M14 3v4h4M9 13h6M9 17h6"/>',
    "agregar": '<circle cx="12" cy="12" r="9"/><path d="M12 8v8M8 12h8"/>',
    "auditoria": '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
    "mensajes": '<path d="M4 5h16v11H8l-4 4z"/>',
    "cuenta": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 4-6 8-6s8 2 8 6"/>',
    "ayuda": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.7M12 17h.01"/>',
    "salir": '<path d="M9 21H5V3h4M16 17l5-5-5-5M21 12H9"/>',
    "bodega": '<path d="M3 7l9-4 9 4-9 4z"/><path d="M3 7v10l9 4 9-4V7M12 11v10"/>',
    "escudo": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
    "candado": '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "costo": '<path d="M12 2v20M17 6H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/>',
    "editar": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13 7l4 4"/>',
    "descargar": '<path d="M12 3v12M7 10l5 5 5-5M4 21h16"/>',
}


# ¿POR QUÉ ASÍ? Íconos SVG propios en el código (y no una librería externa como Font Awesome): no se descarga nada de
# internet, funcionan sin conexión en faena y heredan el color del texto (currentColor). mark_safe se usa SOLO porque
# el SVG lo escribimos nosotros, nunca con datos del usuario. aria-hidden=true para que los lectores de pantalla lean
# el texto y no el ícono.
@register.simple_tag
def icono(nombre, clase="ico"):  # Etiqueta {% icono %}: dibuja un ícono SVG
    trazo = ICONOS.get(nombre, ICONOS["documento"])  # Trazo del ícono pedido (o uno genérico si no existe)
    # Devuelve el SVG listo para insertar
    return mark_safe(
        f'<svg class="{clase}" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" '
        f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">'
        f"{trazo}</svg>"
    )

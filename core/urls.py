# urls.py = el MAPA DE DIRECCIONES del sistema.
# Cada línea path(...) dice: 'cuando alguien entre a ESTA dirección, la atiende ESTA función de views.py'.
# Formato: path("dirección/", función_que_la_atiende, name="nombre_corto").
# El name sirve para referirse a la página desde el código sin escribir la dirección a mano (reverse("panel")).
# 
from django.contrib.auth import views as auth_views
from django.urls import path  # path: une una URL con su vista
from django.views.generic import TemplateView  # TemplateView: muestra una plantilla sin lógica

from . import views  # Las vistas del proyecto

# Lista de todas las direcciones. Django la recorre de arriba hacia abajo hasta encontrar la que coincide.
# ¿POR QUÉ ASÍ? Rutas en español y legibles (/ordenes/, /activos/5/): los usuarios son de habla hispana y una URL clara
# ayuda a soporte cuando alguien dice 'me sale error en tal página'.
urlpatterns = [
    # Acceso (no hay registro público: las cuentas las crea administración)
    # Pantalla de inicio de sesión (usa la clase LoginView de views.py, que bloquea tras 5 intentos fallidos).
    path("login/", views.LoginView.as_view(), name="login"),
    # Cerrar sesión (vista que ya trae Django).
    path("salir/", auth_views.LogoutView.as_view(), name="logout"),
    # Recuperar contraseña: el usuario escribe su correo y se le envía un enlace de un solo uso.
    path("recuperar/", views.RecuperarView.as_view(), name="recuperar"),
    # Página que confirma 'te enviamos el correo' (solo muestra un HTML, no tiene lógica).
    path("recuperar/enviado/", TemplateView.as_view(template_name="registration/recuperar_enviado.html"), name="recuperar_enviado"),
    # Enlace que llega por correo: <uidb64> identifica al usuario y <token> es la clave de un solo uso.
    path("recuperar/<uidb64>/<token>/", views.RecuperarConfirmarView.as_view(), name="password_reset_confirm"),
    # Página final: 'tu contraseña fue cambiada'.
    path("recuperar/listo/", TemplateView.as_view(template_name="registration/recuperar_listo.html"), name="recuperar_listo"),
    # Mi cuenta: el usuario ve y cambia su correo.
    path("cuenta/", views.mi_cuenta, name="mi_cuenta"),
    # Cambiar la contraseña estando con la sesión iniciada.
    path("cuenta/clave/", views.CambiarClaveView.as_view(), name="cambiar_clave"),

    # Dirección raíz (""): el panel principal. Muestra un panel distinto según el rol del usuario.
    path("", views.panel, name="panel"),
    # Lista de avisos (notificaciones) del usuario.
    path("avisos/", views.avisos, name="avisos"),
    path("avisos/nuevo/", views.crear_aviso, name="crear_aviso"),  # v2.3: cualquier usuario puede escribir un aviso
    # v2.3: abrir un aviso (lo deja como leído y lleva a su página) y marcarlo o desmarcarlo como importante.
    # ¿POR QUÉ ASÍ? Son direcciones propias con el número del aviso porque cambian datos y se envían por POST; la
    # vista busca el aviso DENTRO de los avisos del usuario, así nadie puede abrir o marcar avisos de otra persona.
    path("avisos/<int:pk>/abrir/", views.abrir_aviso, name="abrir_aviso"),
    path("avisos/<int:pk>/importante/", views.marcar_importante, name="marcar_importante"),
    # Búsqueda rápida por patente o nombre de equipo (la barra de arriba).
    path("buscar/", views.buscar, name="buscar"),
    # Consulta de flota: qué equipos están disponibles y cuánto les falta para su mantención.
    path("flota/", views.consulta_flota, name="consulta_flota"),
    # Reporte de entrega: el operador anota km/horas, la condición del equipo y fotos.
    path("reporte-entrega/", views.reporte_entrega, name="reporte_entrega"),

    # Lista de órdenes de trabajo (OT).
    path("ordenes/", views.lista_ordenes, name="lista_ordenes"),
    # Editar una OT: <int:pk> es el número interno (id) de la OT en la base de datos.
    # CONCEPTO · <int:pk> en la URL: captura un número de la dirección (/activos/5/) y se lo pasa a la vista como pk=5.
    #   pk = 'primary key', el id del registro.
    path("ordenes/<int:pk>/editar/", views.editar_ot, name="editar_ot"),
    # Aprobar o rechazar un costo que superó en más de 15 % lo estimado (solo administración).
    path("aprobaciones/<int:pk>/", views.aprobar_costo, name="aprobar_costo"),

    # Lista de equipos (activos).
    path("activos/", views.lista_activos, name="lista_activos"),
    # Hoja de vida de un equipo: datos, lecturas, OT, documentos e historial.
    path("activos/<int:pk>/", views.hoja_vida, name="hoja_vida"),
    # Crear la OT preventiva de un equipo (solo por POST, un GET no crea nada).
    path("activos/<int:pk>/crear-ot/", views.crear_ot_preventiva, name="crear_ot_preventiva"),
    # Documentos de un equipo (permiso de circulación, revisión técnica, etc.).
    path("activos/<int:pk>/documentos/", views.documentos_activo, name="documentos_activo"),
    # HSEQ revisa un documento: lo aprueba o lo rechaza con motivo.
    path("documentos/<int:pk>/revisar/", views.revisar_documento, name="revisar_documento"),

    # Asignaciones: qué equipo está en qué contrato y entre qué fechas.
    path("asignaciones/", views.asignaciones, name="asignaciones"),
    # Suspender una asignación vigente.
    path("asignaciones/<int:pk>/suspender/", views.suspender_asignacion, name="suspender_asignacion"),

    # Crear un equipo nuevo (misma función que editar; si no hay pk, es nuevo).
    path("activos/nuevo/", views.activo_form, name="activo_nuevo"),
    # Editar un equipo existente.
    path("activos/<int:pk>/editar/", views.activo_form, name="activo_editar"),

    # Configuración del negocio (antes en /admin/): contratos, tipos de equipo y tipos de documento
    # Mantenedores: <slug:clave> dice qué catálogo es (contratos, tipos de equipo o tipos de documento).
    # v2.3: ficha completa de un contrato (equipos, personas, historial de asignaciones y OT con costos).
    # ¿POR QUÉ ASÍ? Dirección propia con el número del contrato: se puede abrir, recargar y compartir por enlace.
    path("configuracion/contratos/<int:pk>/ficha/", views.contrato_detalle, name="contrato_detalle"),
    path("configuracion/<slug:clave>/", views.catalogo, name="catalogo"),
    # Editar un elemento de ese catálogo.
    path("configuracion/<slug:clave>/<int:pk>/", views.catalogo, name="catalogo_editar"),
    # Activar o desactivar un elemento del catálogo.
    path("configuracion/<slug:clave>/<int:pk>/activar/", views.catalogo_activar, name="catalogo_activar"),
    # Registro de auditoría: quién hizo qué y cuándo (solo administración).
    path("auditoria/", views.auditoria, name="auditoria"),
    # Página de ayuda para el usuario.
    path("ayuda/", views.ayuda, name="ayuda"),

    # Lista de usuarios (solo administración).
    path("usuarios/", views.usuarios, name="usuarios"),
    # Crear un usuario nuevo.
    path("usuarios/nuevo/", views.usuario_form, name="usuario_nuevo"),
    # Editar un usuario existente.
    path("usuarios/<int:pk>/", views.usuario_form, name="usuario_editar"),
    # Activar o desactivar una cuenta (no se borra, para no perder la auditoría).
    path("usuarios/<int:pk>/activar/", views.usuario_activar, name="usuario_activar"),

    # API: entrega los equipos en formato JSON (datos para otra aplicación). Aplica las mismas reglas de permisos.
    path("api/activos/", views.api_activos, name="api_activos"),
    # API: un equipo en JSON. Al operador nunca se le entregan costos.
    path("api/activos/<int:pk>/", views.api_activo, name="api_activo"),
    # API: una OT en JSON.
    path("api/ordenes/<int:pk>/", views.api_ot, name="api_ot"),

    # Catálogo de mensajes del sistema (para revisar textos de error y avisos).
    path("mensajes/", views.catalogo_mensajes, name="mensajes"),
    # Página de demostración del mensaje 'acceso denegado' (403).
    path("mensajes/acceso-denegado/", views.acceso_denegado, name="acceso_denegado_demo"),
]

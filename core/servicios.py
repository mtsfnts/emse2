"""Reglas del negocio de SIGA EMSE, separadas de las vistas para poder probarlas y reutilizarlas
(pantallas, tareas programadas y pruebas automáticas).

Ingeniería de Software:
- Capa de NEGOCIO de la arquitectura en capas: no depende de las pantallas.
- Facade (GoF): funciones como crear_asignacion(), abrir_ot() y tareas_programadas() ofrecen una operación simple
  que por dentro valida, usa transacciones, audita y avisa.
- Bajo acoplamiento / alta cohesión (GRASP): la misma regla se usa desde views.py, desde el comando
  tareas_programadas (cron) y desde core/tests.py, sin copiarla.
- aviso_umbral() lo invocan el observador de lecturas (core/signals.py, patrón Observer) y la tarea programada
  revisar_umbrales(), que revisa cada 15 minutos por si algún aviso no salió.
"""
from datetime import datetime, time, timedelta  # Fechas, horas y diferencias de tiempo
# servicios.py = el CEREBRO: aquí están las REGLAS DE LA EMPRESA EMSE (avisos, asignaciones, documentos, OT).
# Las usan las vistas (views.py), las tareas automáticas (cron) y las pruebas, sin copiar el código.
# 
from zoneinfo import ZoneInfo

from django.conf import settings  # Configuración (zona horaria, hora de corte, días de aviso)
from django.contrib.auth import get_user_model  # v2.3: para buscar a las personas de la faena
from django.core.exceptions import ValidationError  # Error de validación que la vista muestra junto al campo
from django.db import IntegrityError, transaction  # IntegrityError: la base rechazó algo; transaction: todo o nada
from django.urls import reverse  # URL a partir del nombre de la ruta
from django.utils import timezone  # Fecha y hora actuales con zona horaria

# Tablas que usan estas reglas
from .models import (
    Activo, Asignacion, DocumentoEquipo, Lectura, OrdenTrabajo, auditar,
)
# notificar() crea el aviso en la plataforma y envía el correo; usuarios_con_rol() busca a quién avisar.
from .notificaciones import notificar, usuarios_con_rol

User = get_user_model()  # Modelo de usuario configurado en el proyecto


# 9500 -> '9.500' y 150000 -> '$150.000'.
# ¿POR QUÉ ASÍ? Copia local del formato de miles (también existe en views.py) para que la capa de servicios no dependa
# de la capa de vistas: las capas de abajo nunca importan a las de arriba (arquitectura en capas).
def _miles(n):
    return f"{n:,}".replace(",", ".")  # 9620 -> '9.620'


# ¿POR QUÉ ASÍ? Se arma sobre _miles para que todos los montos de los correos se vean igual ($12.500).
def _pesos(n):  # Formato de pesos chilenos
    return "$" + _miles(n)  # 12500 -> '$12.500'


# ---------------------------------------------------------------------------
# Hora de Chile (RN-10)
# ---------------------------------------------------------------------------
# Zona horaria de Chile (America/Santiago, en settings.py).
# ¿POR QUÉ ASÍ? La zona se lee de settings.TIME_ZONE (America/Santiago) con ZoneInfo de Python: así el cambio de
# horario de invierno/verano de Chile lo maneja la base de datos de zonas (paquete tzdata), no un '-3' o '-4' fijo en
# el código.
def zona_chile():
    return ZoneInfo(settings.TIME_ZONE)  # Zona horaria America/Santiago


# Qué día de jornada es un momento dado, en hora de Chile.
# ¿POR QUÉ ASÍ? Convierte un instante (guardado en UTC) al día de la jornada en Chile. Sin esto, un reporte de las
# 22:00 se contaría como del día siguiente y la regla de 'reporte por jornada' fallaría de noche.
def jornada_de(momento):
    """Fecha de la jornada en hora de Chile para un instante (aware)."""
    return timezone.localtime(momento, zona_chile()).date()  # Fecha (día) en Chile de un momento dado


# Momento exacto de la hora de corte de un día (ej. 20:00 hora de Chile, respetando el cambio de horario).
# ¿POR QUÉ ASÍ? La hora de corte (20:00) viene de settings.HORA_CORTE para poder cambiarla sin tocar el código. Se
# combina fecha + hora + zona de Chile para obtener el instante exacto aunque ese día cambie el horario.
def momento_corte(fecha):
    """Instante de la hora de corte de una jornada, en hora de Chile (considera el cambio de horario)."""
    # Separa '20:00' en hora 20 y minuto 0.
    hora, minuto = (int(x) for x in settings.HORA_CORTE.split(":"))
    return datetime.combine(fecha, time(hora, minuto), tzinfo=zona_chile())  # Fecha + hora de corte, en hora de Chile


# Fecha de hoy en Chile.
# ¿POR QUÉ ASÍ? Función propia 'hoy()' en vez de llamar date.today(): date.today() usa la hora del SERVIDOR (que puede
# estar en UTC) y timezone.localdate() usa la de Chile. Además, un solo lugar facilita simular fechas en las pruebas.
def hoy():
    return timezone.localdate()  # Fecha de hoy en Chile


# ---------------------------------------------------------------------------
# Eventos de aviso (sección 5 de la pauta)
# ---------------------------------------------------------------------------
# AVISO 1: el equipo llegó a su umbral (ej. 9.500 km). Se avisa a todo Mantenimiento.
# ¿POR QUÉ ASÍ? Cada evento de aviso es una función con nombre propio (aviso_umbral, aviso_falla...) que llama a la
# función común notificar(): el formato del aviso y del correo es siempre el mismo y cada evento solo decide QUÉ decir
# y A QUIÉN. La clave incluye la última mantención: se avisa UNA vez por ciclo, aunque la tarea corra cada 15 minutos.
def aviso_umbral(activo):
    """Evento 1: el equipo llegó al umbral de aviso preventivo."""
    # notificar(evento, a_quiénes, título, detalle, enlace, clave).
    return notificar(
        1, usuarios_con_rol("Mantenimiento"),
        f"{activo.codigo} llegó al umbral de aviso preventivo",
        [("Equipo", str(activo)), ("Lectura actual", f"{_miles(activo.lectura_actual)} {activo.unidad}"),
         ("Umbral de aviso", f"{_miles(activo.proximo_aviso)} {activo.unidad}"),
         ("Próxima mantención", f"{_miles(activo.proxima_mantencion)} {activo.unidad}")],
        # La clave incluye la última mantención: así se avisa UNA vez por ciclo de mantención.
        reverse("hoja_vida", args=[activo.pk]), clave=f"umbral-{activo.pk}-{activo.ultima_mantencion_en}",
    )


# AVISO 2: un operador reportó una falla (ya se creó la OT correctiva). Se avisa a Mantenimiento.
# ¿POR QUÉ ASÍ? El aviso de falla va a Mantenimiento con el enlace DIRECTO a la OT correctiva ya creada: quien lo lee
# puede actuar de inmediato. No se adjuntan fotos al correo (pesan y podrían filtrarse); se ven en el sistema con
# permiso.
def aviso_falla(lectura, ot):
    """Evento 2: reporte de entrega con falla. Sin fotos adjuntas."""
    contrato = ot.contrato.denominacion if ot.contrato else "Sin contrato"  # Nombre del contrato o 'Sin contrato'
    lineas = [("Equipo", str(lectura.activo)), ("Contrato", contrato),
              ("Condición informada", f"{lectura.get_condicion_display()}. {lectura.observaciones}".strip()),
              ("OT correctiva", ot.numero)]
    titulo = f"Falla reportada en {lectura.activo.codigo}: {ot.numero}"
    # Aviso + correo a Mantenimiento (con enlace a la OT, que es quien la trabaja).
    avisos = notificar(2, usuarios_con_rol("Mantenimiento"), titulo, lineas, reverse("editar_ot", args=[ot.pk]),
                       clave=f"falla-{lectura.pk}", alcance="rol", rol_destino="Mantenimiento", contrato=ot.contrato)
    # v2.3: si hay falla, se avisa también a la FAENA (las personas del contrato del equipo), como pidió el equipo.
    # ¿POR QUÉ ASÍ? La faena necesita saber que ese equipo no está operativo para organizar el trabajo. Se excluye a
    # Mantenimiento (ya recibió el suyo) y a quien hizo el reporte (ya lo sabe). El enlace va a la hoja de vida del
    # equipo y no a la OT: el operador no tiene permiso para abrir OT. Un reporte SIN falla no avisa a nadie (así lo
    # decidió el equipo: evita llenar de avisos a la faena con cada entrega normal).
    if ot.contrato:
        faena = User.objects.filter(is_active=True, perfil__contratos=ot.contrato).exclude(
            pk__in=usuarios_con_rol("Mantenimiento").values("pk")).exclude(pk=lectura.autor_id).distinct()
        avisos += notificar(2, faena, titulo, lineas, reverse("hoja_vida", args=[lectura.activo.pk]),
                            clave=f"falla-{lectura.pk}", alcance="faena", contrato=ot.contrato)
    return avisos


# AVISO 3: pasó la hora de corte y un equipo asignado no tiene reporte de entrega.
# ¿POR QUÉ ASÍ? La clave combina equipo + jornada: un equipo sin reporte genera UN aviso por día, aunque la revisión
# corra muchas veces después de la hora de corte.
def aviso_sin_reporte(asignacion, jornada):
    """Evento 3: equipo asignado sin reporte de entrega a la hora de corte."""
    # Aviso + correo a Mantenimiento
    return notificar(
        3, usuarios_con_rol("Mantenimiento"),
        f"{asignacion.activo.codigo} sin reporte de entrega el {jornada:%d-%m-%Y}",
        [("Equipo", str(asignacion.activo)), ("Contrato", asignacion.contrato.denominacion),
         ("Jornada sin reporte", f"{jornada:%d-%m-%Y} (corte {settings.HORA_CORTE} h)")],
        reverse("hoja_vida", args=[asignacion.activo.pk]), clave=f"sinreporte-{asignacion.activo_id}-{jornada}",
    )


# AVISO 4: asignación nueva o suspendida. Se avisa a los operadores de ese contrato.
# ¿POR QUÉ ASÍ? Se avisa a los operadores del contrato porque son quienes usan el equipo: necesitan saber si se les
# asignó o se les quitó. Si fue suspensión, el motivo va en el aviso para que no tengan que preguntar.
def aviso_asignacion(asignacion):
    """Evento 4: asignación nueva o suspendida, a los operadores del contrato."""
    suspendida = asignacion.estado == "suspendida"  # ¿Es una suspensión (o una asignación nueva)?
    # Datos del aviso
    lineas = [("Equipo", str(asignacion.activo)), ("Contrato", asignacion.contrato.denominacion),
              ("Fechas", f"{asignacion.desde:%d-%m-%Y} al {asignacion.hasta:%d-%m-%Y}")]
    # Si se suspendió, se agrega el motivo.
    if suspendida:
        lineas.append(("Motivo de la suspensión", asignacion.motivo_suspension))  # Agrega el motivo
    titulo = (f"Asignación suspendida: {asignacion.activo.codigo}" if suspendida  # Título según el caso
              else f"Nueva asignación: {asignacion.activo.codigo} en {asignacion.contrato.denominacion}")
    # Aviso + correo
    return notificar(
        # Solo los operadores del contrato de la asignación.
        4, usuarios_con_rol("Operador", contrato=asignacion.contrato), titulo, lineas,
        reverse("panel"), clave=f"asignacion-{asignacion.pk}-{asignacion.estado}",
    )


# AVISO 5: el costo de una OT superó en más de 15 % lo estimado. Se avisa a administración para que apruebe.
# ¿POR QUÉ ASÍ? El aviso de sobrecosto va SOLO a Administración (quien aprueba) con el enlace a la pantalla de
# aprobación. Los montos se muestran porque Administración sí ve costos.
def aviso_costo(aprobacion):
    """Evento 5: costo de la OT más de 15 % sobre lo estimado, a administración."""
    ot = aprobacion.orden  # OT a la que pertenece la aprobación
    # Aviso + correo a administración
    return notificar(
        5, usuarios_con_rol("Administrador"),
        f"{ot.numero} supera en más de 15 % su costo estimado",
        [("Orden de trabajo", f"{ot.numero} · {ot.activo}"), ("Monto estimado", _pesos(aprobacion.monto_estimado)),
         ("Monto real", _pesos(aprobacion.monto_real))],
        reverse("aprobar_costo", args=[aprobacion.pk]), clave=f"costo-{aprobacion.pk}",
    )


# AVISO 6: se cerró una OT. A administración y a los operadores del contrato (sin costos).
# ¿POR QUÉ ASÍ? Se avisa a Administración (con enlace a la OT) y, por separado, a los operadores del contrato SIN
# costos (RN-05): a ellos solo les interesa que el equipo volvió a estar disponible.
def aviso_ot_cerrada(ot):
    """Evento 6: OT cerrada, a administración y a los operadores del contrato. Sin costos."""
    # Datos del aviso
    lineas = [("Equipo", str(ot.activo)), ("Orden de trabajo", ot.numero),
              ("Fecha de cierre", f"{ot.fecha_termino:%d-%m-%Y}"), ("Estado", ot.get_estado_display()),
              ("Estado del equipo", ot.activo.get_estado_display())]
    # Aviso a administración
    avisos = notificar(6, usuarios_con_rol("Administrador"), f"{ot.numero} cerrada ({ot.activo.codigo})", lineas,
                       reverse("editar_ot", args=[ot.pk]), clave=f"cerrada-{ot.pk}")
    # Si la OT tiene contrato, también se avisa a sus operadores.
    if ot.contrato:
        # ...y a los operadores del contrato
        avisos += notificar(6, usuarios_con_rol("Operador", contrato=ot.contrato),
                            f"{ot.activo.codigo} terminó su mantención", lineas,
                            reverse("hoja_vida", args=[ot.activo.pk]), clave=f"cerrada-{ot.pk}")
    return avisos  # Avisos creados


# AVISO 7: documento observado, rechazado, por vencer o vencido. A administración y HSEQ.
# ¿POR QUÉ ASÍ? Un solo tipo de aviso para documentos con distintas 'situaciones' (observado, rechazado, por vencer,
# vencido): el mismo formato sirve para todos y la clave evita repetir el mismo aviso.
def aviso_documento(documento, situacion, motivo="", clave=""):
    """Evento 7: documento observado, rechazado, por vencer en 30 días o vencido. A administración y HSEQ."""
    lineas = [("Equipo", str(documento.activo)), ("Tipo de documento", documento.tipo.nombre)]  # Datos del aviso
    if situacion in ("por vencer", "vencido"):  # Si vence pronto o ya venció...
        lineas.append(("Fecha de vencimiento", f"{documento.fecha_vencimiento:%d-%m-%Y}"))  # ...se agrega la fecha
    lineas.append(("Estado", situacion.capitalize()))  # Estado con mayúscula inicial
    if motivo:  # Si hay motivo...
        lineas.append(("Motivo", motivo))  # ...se agrega
    # Aviso + correo a HSEQ
    return notificar(
        7, usuarios_con_rol("Administrador", "HSEQ"),
        f"Documento {situacion}: {documento.tipo.nombre} de {documento.activo.codigo}", lineas,
        reverse("documentos_activo", args=[documento.activo.pk]), clave=clave or f"doc-{documento.pk}-{situacion}",
    )


# ---------------------------------------------------------------------------
# Asignaciones (RQ-11, RQ-15, RQ-16)
# ---------------------------------------------------------------------------
# Revisa si un equipo se puede asignar y devuelve la lista de motivos si no se puede.
# ¿POR QUÉ ASÍ? Devuelve una LISTA de motivos en lenguaje de la operación (y no True/False): el usuario necesita saber
# POR QUÉ no puede asignar el equipo y qué hacer. Primero recalcula el estado del equipo para no decidir con datos
# viejos.
def motivos_no_asignable(activo, desde, hasta):
    """Lista de razones, en lenguaje de la operación, por las que el equipo no se puede asignar."""
    motivos = []  # Lista de motivos (vacía = sí se puede asignar)
    # Primero actualiza su estado.
    activo.recalcular_estado()
    # No se asigna si tiene una OT abierta...
    if activo.tiene_ot_abierta:
        motivos.append("tiene una orden de trabajo abierta (está en mantención)")  # Motivo
    # ...o si no está 'Disponible'...
    elif activo.estado != "disponible":
        motivos.append(f"su estado es «{activo.get_estado_display()}»")  # Motivo
    # ...o si le falta algún documento vigente en TODO el período.
    faltan = activo.documentos_faltantes(desde, hasta)
    if faltan:  # Si faltan documentos...
        # ...motivo con la lista
        motivos.append("no tiene aprobados y vigentes durante todo el período: " + ", ".join(faltan))
    return motivos  # Devuelve los motivos


# REGLA: CREAR UNA ASIGNACIÓN (equipo -> contrato entre dos fechas).
# Junta todos los errores y, si hay alguno, los devuelve para mostrarlos junto a cada campo.
# ¿POR QUÉ ASÍ? REGLA DE NEGOCIO en la capa de servicios (patrón Facade): la vista, las pruebas y los comandos llaman
# a esta única función. Junta TODOS los errores por campo antes de responder, para que el usuario los corrija de una
# vez. Se guarda dentro de una transacción y la base además impide solapes (migración 0007): si dos personas asignan
# el mismo equipo a la vez, solo una asignación pasa.
def crear_asignacion(activo, contrato, desde, hasta, usuario):
    errores = {}  # Errores por campo
    # 'hasta' no puede ser antes que 'desde',
    if hasta < desde:
        errores["hasta"] = "La fecha de término no puede ser anterior a la de inicio."  # Error junto a 'hasta'
    # no puede empezar en el pasado,
    if desde < hoy():
        errores["desde"] = "La asignación no puede comenzar en una fecha pasada."  # Error junto a 'desde'
    # el contrato tiene que estar vigente,
    if not contrato.activo:
        errores["contrato"] = "El contrato está desactivado."  # Error junto a 'contrato'
    if not errores:  # Solo si lo anterior está bien...
        # el equipo tiene que poder asignarse (función de arriba),
        motivos = motivos_no_asignable(activo, desde, hasta)
        if motivos:  # Si hay motivos...
            # ...error junto al equipo
            errores["activo"] = f"{activo.codigo} no se puede asignar: " + "; ".join(motivos) + "."
    if not errores:  # Solo si sigue sin errores...
        # y no se puede cruzar con otra asignación vigente del mismo equipo.
        choque = Asignacion.objects.filter(activo=activo, estado="vigente", desde__lte=hasta, hasta__gte=desde).first()
        if choque:  # Si se cruza con otra...
            # ...error con las fechas de la otra asignación
            errores["desde"] = f"Se solapa con la asignación a {choque.contrato.denominacion} del {choque.desde:%d-%m-%Y} al {choque.hasta:%d-%m-%Y}."
    # Si hubo errores, se lanzan como ValidationError (la vista los muestra).
    if errores:
        raise ValidationError(errores)  # Lanza todos los errores juntos
    # Se guarda. Si justo otra persona asignó el mismo equipo en el mismo momento, la BASE DE DATOS lo rechaza (trigger de la migración 0007).
    try:
        with transaction.atomic():  # Todo o nada
            # Crea la asignación
            asignacion = Asignacion.objects.create(activo=activo, contrato=contrato, desde=desde, hasta=hasta, creada_por=usuario)
    except IntegrityError:
        # Otra solicitud registró una asignación solapada al mismo tiempo: la base de datos la rechazó (RQ-16)
        raise ValidationError({"desde": "Otra persona acaba de asignar este equipo en esas fechas. Revise y vuelva a intentar."})
    # Actualiza el contrato actual del equipo,
    sincronizar_contrato(activo)
    # deja constancia en la auditoría,
    auditar(usuario, "Asignar equipo", asignacion)
    # y avisa a los operadores del contrato.
    aviso_asignacion(asignacion)
    return asignacion  # Devuelve la asignación creada


# REGLA: SUSPENDER UNA ASIGNACIÓN con su motivo.
# ¿POR QUÉ ASÍ? Suspender (y no borrar) la asignación: queda el historial y el motivo. Si ya estaba suspendida no se
# repite nada (operación idempotente: no duplica avisos ni auditoría). update_fields guarda solo las 2 columnas que
# cambiaron.
def suspender_asignacion(asignacion, motivo, usuario=None):
    # Si ya estaba suspendida, no hace nada.
    if asignacion.estado == "suspendida":
        return asignacion  # Termina sin cambios
    asignacion.estado = "suspendida"  # Cambia el estado
    # El motivo se corta a 200 caracteres (largo de la columna).
    asignacion.motivo_suspension = motivo[:200]
    asignacion.save(update_fields=["estado", "motivo_suspension"])  # Guarda solo esos dos campos
    # Auditoría y aviso a los operadores.
    auditar(usuario, "Suspender asignación", asignacion, motivo)
    aviso_asignacion(asignacion)  # Avisa a los operadores
    return asignacion  # Devuelve la asignación


# Deja en el equipo el contrato de su asignación vigente.
# ¿POR QUÉ ASÍ? El contrato que muestra el equipo se SINCRONIZA desde su asignación vigente: la asignación (con
# fechas) es la fuente de verdad y el campo contrato es una copia para mostrar y filtrar rápido.
def sincronizar_contrato(activo, fecha=None):
    """El contrato actual del equipo es el de su asignación vigente."""
    asignacion = activo.asignacion_vigente(fecha)  # Asignación vigente en esa fecha
    if asignacion and activo.contrato_id != asignacion.contrato_id:  # Si el contrato del equipo no coincide...
        activo.contrato = asignacion.contrato  # ...se actualiza
        activo.save(update_fields=["contrato"])  # ...y se guarda solo ese campo


# ---------------------------------------------------------------------------
# Documentos (RQ-11, RQ-12)
# ---------------------------------------------------------------------------
# ¿Hay otro documento del mismo tipo, aprobado y que vence después? (entonces el vencido ya fue reemplazado)
# ¿POR QUÉ ASÍ? Si un documento vencido ya fue reemplazado por uno nuevo aprobado, no debe bloquear el equipo ni
# generar avisos. Se usa .exists() porque solo importa si hay uno, no cuántos.
def documento_reemplazado(documento):
    """Hay otro documento del mismo tipo, aprobado y con vencimiento posterior."""
    # ¿Hay otro documento aprobado del mismo tipo que vence después?
    return DocumentoEquipo.objects.filter(
        activo=documento.activo, tipo=documento.tipo, estado="aprobado",
        fecha_vencimiento__gt=documento.fecha_vencimiento,
    ).exists()


# REGLA DIARIA DE DOCUMENTOS (la corre la tarea programada):
# bloquea equipos con documentos vencidos, suspende sus asignaciones y avisa los que vencen pronto.
# ¿POR QUÉ ASÍ? Revisión DIARIA (la corre la tarea programada) y no 'al abrir la pantalla': un documento vence aunque
# nadie mire el sistema ese día. Bloquea el equipo, suspende sus asignaciones y avisa. Devuelve un resumen para que el
# comando muestre qué hizo (útil para revisar y para las pruebas).
def revisar_documentos(fecha=None):
    """Bloquea equipos con documentos vencidos, suspende sus asignaciones y avisa vencimientos próximos."""
    fecha = fecha or hoy()  # Si no se indica fecha, hoy
    # Para informar qué se hizo.
    resultado = {"bloqueados": [], "por_vencer": [], "vencidos": []}
    # Documentos aprobados (con sus tablas relacionadas en una sola consulta)
    aprobados = DocumentoEquipo.objects.filter(estado="aprobado").select_related("activo__tipo", "tipo")

    # Por cada documento aprobado que YA VENCIÓ:
    for doc in aprobados.filter(fecha_vencimiento__lt=fecha):
        # si ya se subió uno nuevo que lo reemplaza, se ignora,
        if documento_reemplazado(doc):
            continue  # Se salta
        activo = doc.activo  # Equipo del documento
        # ¿ese documento es exigido para este tipo de equipo?
        exigido = activo.tipo.documentos_exigidos.filter(pk=doc.tipo_id, activo=True).exists()
        # Si es exigido y el equipo quedó sin ese documento vigente...
        if exigido and activo.documentos_faltantes(fecha):
            # ...el equipo pasa a 'Bloqueado por documentación' (y queda en la auditoría como hecho por el 'Sistema')...
            if activo.estado == "disponible":
                activo.estado = "bloqueado"  # Bloqueado
                activo.save(update_fields=["estado"])  # Guarda solo el estado
                # Auditoría (usuario None = el sistema)
                auditar(None, "Bloqueo por documentación", activo, f"{doc.tipo} vencido el {doc.fecha_vencimiento:%d-%m-%Y}")
                resultado["bloqueados"].append(activo)  # Para el resumen
            motivo = f"{doc.tipo.nombre} vencido el {doc.fecha_vencimiento:%d-%m-%Y}"  # Motivo de la suspensión
            # ...y se suspenden sus asignaciones vigentes.
            for asignacion in activo.asignaciones.filter(estado="vigente", hasta__gte=fecha):
                suspender_asignacion(asignacion, motivo)  # Suspende y avisa
        # Avisa que el documento venció (una sola vez, gracias a la clave).
        if aviso_documento(doc, "vencido", clave=f"doc-{doc.pk}-vencido"):
            resultado["vencidos"].append(doc)  # Para el resumen

    # Fecha límite: hoy + 30 días.
    limite = fecha + timedelta(days=settings.DIAS_AVISO_DOCUMENTO)
    # Por cada documento que vence dentro de los próximos 30 días, avisa (una sola vez).
    for doc in aprobados.filter(fecha_vencimiento__gte=fecha, fecha_vencimiento__lte=limite):
        if documento_reemplazado(doc):  # Si ya fue reemplazado...
            continue  # ...se salta
        # Avisa 'por vencer' (una sola vez por la clave)
        if aviso_documento(doc, "por vencer", f"Vence en {(doc.fecha_vencimiento - fecha).days} días.",
                           clave=f"doc-{doc.pk}-porvencer"):
            resultado["por_vencer"].append(doc)  # Para el resumen
    return resultado  # Resumen de lo hecho


# ---------------------------------------------------------------------------
# Hora de corte (RQ-18) y umbrales (RQ-19)
# ---------------------------------------------------------------------------
# REGLA DE HORA DE CORTE: a las 20:00, avisa por cada equipo asignado que no tiene reporte de entrega del día.
# ¿POR QUÉ ASÍ? Recibe 'ahora' como parámetro opcional: en producción es la hora actual, y en las pruebas se le pasa
# una hora fija (ej. 20:05) para probar el caso sin esperar. Revisa el día completo en hora de Chile (inicio 00:00 a
# fin 24:00).
def revisar_jornada(ahora=None):
    """Si ya pasó la hora de corte, avisa a mantenimiento por cada equipo asignado sin reporte de la jornada."""
    ahora = ahora or timezone.now()  # Si no se indica, ahora
    jornada = jornada_de(ahora)  # Jornada (día) a revisar
    # Si todavía no es la hora de corte, no hace nada.
    if ahora < momento_corte(jornada):
        return []  # Nada que avisar
    # Inicio y fin del día en hora de Chile.
    inicio = datetime.combine(jornada, time.min, tzinfo=zona_chile())
    fin = inicio + timedelta(days=1)  # Fin del día
    avisados = []  # Equipos avisados
    # Equipos con asignación vigente hoy.
    asignadas = Asignacion.objects.filter(estado="vigente", desde__lte=jornada, hasta__gte=jornada).select_related("activo", "contrato")
    for asignacion in asignadas:  # Por cada equipo asignado hoy...
        # ¿Tiene alguna lectura hoy?
        con_reporte = Lectura.objects.filter(activo=asignacion.activo, fecha__gte=inicio, fecha__lt=fin).exists()
        # Si no, avisa a Mantenimiento.
        if not con_reporte and aviso_sin_reporte(asignacion, jornada):
            avisados.append(asignacion.activo)  # Para el resumen
    return avisados  # Equipos avisados


# REGLA DE UMBRALES (respaldo del Observer): equipos que pasaron su aviso y no tienen OT preventiva abierta.
# ¿POR QUÉ ASÍ? Respaldo del Observer: el aviso de umbral normalmente sale al registrar la lectura (signals.py), pero
# si un correo falló o la lectura entró por otro camino, esta revisión periódica lo detecta. La clave del aviso impide
# duplicarlo.
def revisar_umbrales():
    avisados = []  # Equipos avisados
    # Equipos activos que pasaron su aviso de mantención
    for activo in Activo.objects.exclude(estado="baja").con_aviso().con_ot_preventiva_abierta():
        # Avisa (si ya se avisó en este ciclo, la clave impide repetirlo).
        if not activo.tiene_ot_preventiva_abierta and aviso_umbral(activo):
            avisados.append(activo)  # Para el resumen
    return avisados  # Equipos avisados


# TAREAS PROGRAMADAS: lo que se revisa automáticamente cada 15 minutos (comando 'python manage.py tareas_programadas').
# Actualiza contratos, revisa documentos, hora de corte y umbrales.
# ¿POR QUÉ ASÍ? Revisiones periódicas con un comando + cron cada 15 min y no con Celery/Redis: para un prototipo
# evita instalar y mantener dos servicios más. Si crece, se cambia solo quién llama a esta función.
def tareas_programadas(ahora=None):
    ahora = ahora or timezone.now()  # Si no se indica, ahora
    fecha = jornada_de(ahora)  # Jornada (día)
    # Asignaciones vigentes hoy...
    for asignacion in Asignacion.objects.filter(estado="vigente", desde__lte=fecha, hasta__gte=fecha).select_related("activo"):
        sincronizar_contrato(asignacion.activo, fecha)  # ...dejan su contrato en el equipo
    # Resumen de las tres revisiones
    return {
        "documentos": revisar_documentos(fecha),
        "sin_reporte": revisar_jornada(ahora),
        "umbrales": revisar_umbrales(),
    }


# ---------------------------------------------------------------------------
# Órdenes de trabajo
# ---------------------------------------------------------------------------
# REGLA: ABRIR UNA OT. La crea con los datos recibidos y recalcula el estado del equipo (pasa a 'En mantención').
# ¿POR QUÉ ASÍ? Patrón Facade: las reglas de negocio (abrir OT, asignar equipos, avisos) viven aquí y no en las
# vistas. Así la misma regla la usan la pantalla, la tarea programada y las pruebas, sin copiar código.
def abrir_ot(activo, usuario, **datos):
    # Crea la OT (quién la abrió queda registrado)
    ot = OrdenTrabajo.objects.create(activo=activo, modificada_por=usuario, **datos)
    activo.recalcular_estado()  # El equipo pasa a 'En mantención'
    return ot  # Devuelve la OT

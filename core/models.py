"""Capa de DATOS y reglas propias de cada entidad (arquitectura en capas, ver README, sección 8).

Ingeniería de Software:
- Repository: los Managers/QuerySets (ActivoQuerySet, OrdenTrabajoQuerySet) y activos_visibles() entregan los
  datos ya filtrados; las vistas no escriben consultas a mano.
- Experto en información (GRASP): cada clase calcula lo que depende de sus propios datos
  (Activo.requiere_aviso, OrdenTrabajo.total_con_t5, OrdenTrabajo.supera_estimado).
- Integridad: las reglas críticas también están en la base (CheckConstraint, UniqueConstraint), así que
  se cumplen aunque dos solicitudes lleguen al mismo tiempo.
- Constantes del negocio en un solo lugar (TASA_COSTO_VARIABLE, MARGEN_APROBACION): cambiarlas no exige
  tocar el resto del código.
"""
# models.py = la BODEGA de datos. Cada 'class X(models.Model)' es una TABLA de la base de datos
# y cada línea 'campo = models.TipoField(...)' es una COLUMNA de esa tabla.
# Django crea las tablas a partir de aquí con 'python manage.py migrate' (archivos de core/migrations/).
# 
from django.conf import settings
from django.db import models  # models: tipos de columnas y relaciones
# Herramientas para consultas: contar, sumar, comparar columnas, 'o' lógico...
from django.db.models import Count, Exists, F, OuterRef, Q, Sum
from django.utils import timezone  # Fecha y hora con zona horaria

# Funciones para validar y dar formato al RUT chileno (core/rut.py).
from .rut import formatear_rut, validar_rut

# Ítems de la revisión de entrega (dato semiestructurado guardado como JSON en Lectura.checklist)
# Lista de lo que el operador revisa al entregar el equipo (se guarda como JSON en la lectura).
CHECKLIST_ENTREGA = [
    ("neumaticos", "Neumáticos"),
    ("luces", "Luces y señalización"),
    ("fluidos", "Niveles de fluidos"),
    ("frenos", "Frenos"),
    ("extintor", "Extintor y kit de emergencia"),
    ("limpieza", "Limpieza / cabina"),
]

# Estados que significan que la OT sigue abierta.
ESTADOS_OT_ABIERTA = ("abierta", "ejecucion", "espera")


# CONSULTAS REUTILIZABLES de equipos (patrón Repository).
# Permite escribir Activo.objects.con_aviso() en vez de repetir el filtro en cada vista.
# ¿POR QUÉ ASÍ? Patrón Repository: las consultas que se repiten ('equipos disponibles', 'OT abiertas') se escriben
# UNA vez aquí y las vistas solo las llaman. Si no, la misma consulta estaría copiada en 5 vistas y habría que corregirla en todas.
class ActivoQuerySet(models.QuerySet):
    # Equipos que ya llegaron a su umbral de aviso.
    # ¿POR QUÉ ASÍ? La comparación se hace con F() dentro de la base de datos (lectura_actual >= última + umbral): la
    # base devuelve solo los equipos que cumplen.
    # Alternativa descartada: traer todos los equipos y preguntar activo.requiere_aviso en Python; con muchos equipos
    # es lento (fue el defecto DEF-09).
    def con_aviso(self):
        """Activos que alcanzaron el umbral de aviso, calculado en la base (rendimiento, DEF-09)."""
        # Regla: km actual >= km de la última mantención + umbral de aviso. F() = comparar columnas DENTRO de la base de datos.
        return self.filter(lectura_actual__gte=F("ultima_mantencion_en") + F("umbral_aviso"))

    # Agrega a cada equipo si tiene o no una OT preventiva abierta (en la misma consulta, más rápido).
    # ¿POR QUÉ ASÍ? Exists(subconsulta) agrega un sí/no a cada equipo en la MISMA consulta. Sin esto, la lista
    # llamaría a tiene_ot_preventiva_abierta una vez por equipo (una consulta extra por fila, problema N+1).
    def con_ot_preventiva_abierta(self):
        # Subconsulta: OT preventivas no cerradas de ESE equipo
        # CONCEPTO · Model.objects.filter(...) = SELECT ... WHERE ... en SQL, pero escrito en Python. Django arma el SQL
        #   con parámetros, por eso no hay inyección SQL. campo__gte = mayor o igual; campo__icontains = contiene (sin importar mayúsculas).
        abiertas = OrdenTrabajo.objects.filter(activo=OuterRef("pk"), tipo="preventiva").exclude(estado="cerrada")
        # Agrega a cada equipo un sí/no calculado por la base (una sola consulta)
        # CONCEPTO · annotate: agrega a cada fila una columna CALCULADA por la base (suma, conteo), sin traer todo a Python.
        return self.annotate(_ot_preventiva_abierta=Exists(abiertas))


# CONSULTAS REUTILIZABLES de órdenes de trabajo (patrón Repository).
# ¿POR QUÉ ASÍ? QuerySet propio (patrón Repository): las consultas que se repiten ('OT abiertas', 'OT con sus costos')
# se escriben una vez aquí y las vistas las usan por nombre. Si la regla cambia, se corrige en un solo lugar.
class OrdenTrabajoQuerySet(models.QuerySet):
    # OT que no están cerradas.
    # ¿POR QUÉ ASÍ? Se define 'abierta' como 'todo menos cerrada' (y no una lista abierta/ejecución/espera): si mañana
    # se agrega un estado nuevo, igual contará como abierta y no quedará escondido.
    def abiertas(self):
        return self.exclude(estado="cerrada")  # Todas menos las cerradas

    # Agrega a cada OT sus totales de costo previsto y real, y cuántos ítems no tienen costo real.
    # ¿POR QUÉ ASÍ? Los totales se calculan con annotate(Sum, Count) en la base, una sola consulta para toda la lista.
    # Las propiedades total_previsto, total_real e items_sin_costo_real revisan primero si ya vienen calculados aquí.
    def con_costos(self):
        """Agrega previsto, real y pendientes en una sola consulta (evita una consulta por OT, DEF-09)."""
        # Agrega columnas calculadas
        return self.annotate(
            _total_previsto=Sum("items__costo_previsto"),
            _total_real=Sum("items__costo_real"),
            # CONCEPTO · Q(...) permite combinar condiciones con | (o) y ~ (no). F('campo') compara una columna con otra de la misma fila.
            _sin_costo=Count("items", filter=Q(items__isnull=False, items__costo_real__isnull=True)),
        )


# ---------------------------------------------------------------------------
# Configuración del negocio (RQ-08): se administra sin tocar el código
# ---------------------------------------------------------------------------
# TABLA Contrato: contrato o centro de costo de EMSE (a qué faena va cada equipo y a quién se le cobra).
# CONCEPTO · Modelo = una TABLA de la base de datos escrita como clase de Python. Cada atributo
#   (CharField, IntegerField, ForeignKey...) es una COLUMNA. Django crea la tabla con 'makemigrations' y 'migrate' (ORM).
# ¿POR QUÉ ASÍ? Los contratos son una tabla (y no una lista fija en el código) para que el Administrador cree o
# desactive contratos sin programar (RQ-08). Tiene campo 'activo' para desactivar en vez de borrar: las OT y
# asignaciones antiguas siguen apuntando a él.
class Contrato(models.Model):
    """Contrato o centro de costo de EMSE."""

    # unique=True: no puede haber dos contratos con el mismo número (lo impide la base de datos).
    numero = models.CharField("Número", max_length=20, unique=True)
    denominacion = models.CharField("Denominación", max_length=100)  # Nombre del contrato
    # Vigente o no. No se borran, se desactivan, para conservar el historial.
    activo = models.BooleanField("Vigente", default=True, help_text="Un contrato desactivado no recibe asignaciones.")

    # Meta = opciones de la tabla: aquí, el orden por defecto al listarlos.
    # CONCEPTO · class Meta: configuración de la tabla que no es una columna: orden por defecto, nombre para mostrar,
    #   permisos propios y restricciones (constraints) que la base de datos hace cumplir.
    # ¿POR QUÉ ASÍ? ordering en Meta define el orden por defecto en TODAS las listas y menús desplegables, sin repetir
    # order_by() en cada vista.
    class Meta:
        ordering = ["denominacion"]  # Orden alfabético

    # __str__ = cómo se muestra un contrato como texto en pantallas y listas.
    # CONCEPTO · __str__: cómo se muestra el registro como texto (en listas, en el admin y en los mensajes).
    # ¿POR QUÉ ASÍ? __str__ muestra nombre y número: en los desplegables hay contratos con nombres parecidos y el
    # número evita elegir el equivocado.
    def __str__(self):
        return f"{self.denominacion} ({self.numero})"  # Cómo se muestra: 'Faena Norte (C-001)'


# TABLA TipoDocumento: tipos de documento (revisión técnica, SOAP, permiso de circulación...).
# ¿POR QUÉ ASÍ? Los tipos de documento son configurables (RQ-08): si mañana se exige un documento nuevo (ej.
# certificado de gases), el Administrador lo crea sin tocar el código. unique=True evita dos 'SOAP' distintos.
class TipoDocumento(models.Model):
    nombre = models.CharField(max_length=60, unique=True)  # Nombre único (no se repite)
    activo = models.BooleanField("Vigente", default=True)  # Se desactiva en vez de borrarse

    # ¿POR QUÉ ASÍ? verbose_name en español para que el panel técnico /admin/ y los mensajes de error muestren 'tipo
    # de documento' y no 'tipodocumento'.
    class Meta:  # Configuración de la tabla
        ordering = ["nombre"]  # Orden alfabético
        verbose_name = "tipo de documento"  # Nombre en singular (admin)
        verbose_name_plural = "tipos de documento"  # Nombre en plural

    # ¿POR QUÉ ASÍ? Se muestra solo el nombre porque es único y es lo que el usuario reconoce.
    def __str__(self):  # Cómo se muestra
        return self.nombre  # Su nombre


# TABLA TipoEquipo: camioneta, grúa horquilla, camión, etc.
# ¿POR QUÉ ASÍ? La relación Muchos a Muchos con TipoDocumento dice QUÉ documentos exige cada tipo de equipo. Así la
# regla 'no se asigna un equipo sin sus documentos' es configurable y no está escrita a mano para cada tipo.
class TipoEquipo(models.Model):
    nombre = models.CharField(max_length=60, unique=True)  # Nombre único
    activo = models.BooleanField("Vigente", default=True)  # Se desactiva en vez de borrarse
    # Muchos a muchos: un tipo de equipo exige varios documentos, y un documento se exige en varios tipos.
    documentos_exigidos = models.ManyToManyField(
        TipoDocumento, blank=True, related_name="tipos_equipo",
        help_text="Documentos que deben estar aprobados y vigentes para asignar un equipo de este tipo.",
    )

    # ¿POR QUÉ ASÍ? Mismo criterio que TipoDocumento: orden alfabético y nombres legibles en español.
    class Meta:  # Configuración de la tabla
        ordering = ["nombre"]  # Orden alfabético
        verbose_name = "tipo de equipo"  # Singular
        verbose_name_plural = "tipos de equipo"  # Plural

    # ¿POR QUÉ ASÍ? Se muestra solo el nombre (único).
    def __str__(self):  # Cómo se muestra
        return self.nombre  # Su nombre


# ---------------------------------------------------------------------------
# Cuentas (RQ-01, RQ-03, RQ-04)
# ---------------------------------------------------------------------------
# TABLA PerfilUsuario: datos extra del usuario que Django no trae (RUT y contratos donde trabaja).
# ¿POR QUÉ ASÍ? Perfil aparte (OneToOne) y no un User propio: así se usa el login, permisos y admin de Django tal cual,
# y solo se agregan los datos que faltan (RUT, contratos). Reemplazar User a mitad de proyecto es riesgoso en Django.
class PerfilUsuario(models.Model):
    """Datos operativos del usuario: RUT y contratos donde trabaja (limitan lo que ve un operador)."""

    # Uno a uno: cada usuario tiene un perfil. CASCADE: si se borra el usuario, se borra su perfil.
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil")
    # RUT único y validado con dígito verificador (validar_rut de rut.py).
    rut = models.CharField("RUT", max_length=12, unique=True, null=True, blank=True, validators=[validar_rut])
    # Contratos donde trabaja; para el operador, limitan qué equipos ve.
    contratos = models.ManyToManyField(Contrato, blank=True, related_name="usuarios")

    # ¿POR QUÉ ASÍ? Nombres en español para el panel técnico /admin/.
    class Meta:  # Configuración de la tabla
        verbose_name = "perfil de usuario"  # Singular
        verbose_name_plural = "perfiles de usuario"  # Plural

    # ¿POR QUÉ ASÍ? Se muestra el usuario con su RUT para distinguir a dos personas con el mismo nombre.
    def __str__(self):  # Cómo se muestra
        return f"{self.usuario} · {self.rut_formateado or 'sin RUT'}"  # Usuario y RUT

    # RUT con puntos y guion: 12.345.678-5.
    # @property = se usa como un campo (perfil.rut_formateado) pero se calcula al momento.
    # CONCEPTO · @property: un método que se usa como si fuera un atributo (activo.proxima_mantencion, sin paréntesis).
    #   Se calcula cada vez que se pide; no es una columna de la base.
    # ¿POR QUÉ ASÍ? El RUT se GUARDA limpio (12345678-5) y se MUESTRA con puntos: guardarlo de una sola forma permite
    # que unique=True detecte duplicados aunque se escriba con o sin puntos. Es @property porque se calcula, no se
    # guarda.
    @property
    def rut_formateado(self):
        return formatear_rut(self.rut)  # RUT con puntos


# Los 5 roles del sistema, en orden de prioridad.
ROLES = ("Administrador", "HSEQ", "Mantenimiento", "Bodega", "Operador")


# Devuelve el rol del usuario (sirve para elegir su panel y su menú y para solo_roles en views.py).
# ¿POR QUÉ ASÍ? Roles = Grupos de Django y no un campo de texto 'rol': cada grupo trae sus permisos (ver, crear, cerrar...)
# y @permission_required los revisa solo. Con un campo de texto habría que escribir los 'if rol ==' en cada vista.
def rol_de(usuario):
    """Rol principal del usuario para elegir su panel y su menú. El acceso real lo deciden los permisos."""
    # El superusuario de Django siempre es Administrador.
    if usuario.is_superuser:
        return "Administrador"  # Rol
    # Grupos de Django a los que pertenece el usuario (cada rol es un grupo con sus permisos).
    grupos = set(usuario.groups.values_list("name", flat=True))
    # Devuelve el primer rol que encuentre, en el orden de ROLES.
    for rol in ROLES:
        if rol in grupos:  # Si pertenece a ese grupo...
            return rol  # ...ese es su rol
    # Si no tiene grupo, se le trata como Operador (el rol con menos permisos: lo más seguro).
    return "Operador"


# Contratos del usuario (o ninguno si no tiene perfil).
# ¿POR QUÉ ASÍ? Si el usuario no tiene perfil, se devuelve una lista VACÍA y no un error ni 'todos': ante la duda, el
# sistema muestra menos (principio de mínimo privilegio).
def contratos_de(usuario):
    try:  # Intenta leer el perfil
        return usuario.perfil.contratos.all()  # Sus contratos
    except PerfilUsuario.DoesNotExist:
        return Contrato.objects.none()  # Sin perfil: ningún contrato (nunca ve equipos de otros)


# EQUIPOS QUE PUEDE VER UN USUARIO. Lo usan casi todas las vistas: es la regla central de confidencialidad.
# ¿POR QUÉ ASÍ? Es la regla central de confidencialidad (RQ-04) y está en UNA función que usan las vistas, la API y el
# Proxy de archivos. El operador ve solo los equipos asignados HOY a sus contratos (por la tabla Asignacion, no por el
# campo contrato del equipo, que puede estar desactualizado).
# Alternativa descartada: filtrar en cada vista por separado; bastaba olvidar una para filtrar datos de otro contrato.
def activos_visibles(usuario, fecha=None):
    """Operador: solo los equipos asignados hoy a sus contratos (RQ-04). Sin contratos no ve equipos.
    El resto de los roles ve toda la flota."""
    # Parte de todos los equipos.
    qs = Activo.objects.all()
    # Si es Operador...
    if rol_de(usuario) == "Operador":
        # ...para la fecha de hoy (o la que se indique)...
        fecha = fecha or timezone.localdate()
        # ...busca asignaciones vigentes del equipo en esa fecha y en alguno de SUS contratos...
        vigentes = Asignacion.objects.filter(
            activo=OuterRef("pk"), estado="vigente", desde__lte=fecha, hasta__gte=fecha,
            contrato__in=contratos_de(usuario),
        )
        # ...y deja solo los equipos que tienen una asignación así.
        qs = qs.filter(Exists(vigentes))
    # Los demás roles ven toda la flota.
    return qs


# ---------------------------------------------------------------------------
# Equipos y hoja de vida (RQ-05, RQ-06, RQ-07)
# ---------------------------------------------------------------------------
# TABLA Activo: un equipo (camioneta, camión, grúa). Es la tabla central del sistema.
# ¿POR QUÉ ASÍ? Activo es la tabla central: todo (lecturas, OT, documentos, asignaciones) cuelga de un equipo. Los
# estados son una lista cerrada (choices) para que no existan valores mal escritos como 'Disponibe'. La pauta
# preventiva (intervalo y umbral) vive en cada equipo porque una camioneta (km) y una grúa (horas) tienen pautas
# distintas.
class Activo(models.Model):
    # Opciones fijas: la unidad de uso es km u horas.
    UNIDADES = [("km", "Kilómetros"), ("h", "Horas")]
    # Opciones fijas del estado del equipo (lo que se guarda y lo que se muestra).
    ESTADOS = [
        ("disponible", "Disponible"),
        ("mantencion", "En mantención"),
        ("detenido", "Detenido esperando repuesto"),
        ("bloqueado", "Bloqueado por documentación"),
        ("baja", "Dado de baja"),
    ]

    # Patente o código, único: no puede haber dos equipos con la misma patente.
    codigo = models.CharField("Patente o código interno", max_length=20, unique=True)
    nombre = models.CharField(max_length=100)  # Nombre del equipo
    # Tipo de equipo. PROTECT: no se puede borrar un tipo si tiene equipos.
    # ¿POR QUÉ ASÍ? PROTECT y no CASCADE: si se borra un tipo de equipo, NO deben desaparecer los equipos con él.
    # PROTECT impide el borrado; por eso los catálogos se DESACTIVAN (campo 'activo') en vez de borrarse.
    # CONCEPTO · ForeignKey = relación 'muchos a uno' (muchos equipos tienen UN tipo). on_delete dice qué pasa si se
    #   borra el 'uno': PROTECT lo impide, CASCADE borra también los hijos, SET_NULL los deja sin relación.
    #   related_name es el nombre para ir al revés: tipo.activos.all() = todos los equipos de ese tipo.
    tipo = models.ForeignKey(TipoEquipo, on_delete=models.PROTECT, related_name="activos")
    marca = models.CharField(max_length=50, blank=True)  # Marca
    modelo = models.CharField(max_length=50, blank=True)  # Modelo
    numero_serie = models.CharField("N° de serie", max_length=50, blank=True)  # Número de serie
    faena = models.CharField("Faena", max_length=100, blank=True)  # Faena donde trabaja
    # Contrato actual. SET_NULL: si se borra el contrato, el equipo queda sin contrato (no se borra).
    contrato = models.ForeignKey(
        Contrato, on_delete=models.SET_NULL, null=True, blank=True, related_name="activos",
        verbose_name="Contrato actual", help_text="Se actualiza con la asignación vigente.",
    )
    anio = models.PositiveSmallIntegerField("Año", null=True, blank=True)  # Año de fabricación
    combustible = models.CharField(max_length=30, blank=True)  # Combustible
    # Estado actual del equipo; por defecto 'Disponible'.
    # CONCEPTO · choices: lista cerrada de valores permitidos (valor guardado, texto que se muestra). get_<campo>_display()
    #   devuelve el texto bonito, por ejemplo 'En mantención' en vez de 'mantencion'.
    estado = models.CharField(max_length=20, choices=ESTADOS, default="disponible")
    # Foto del equipo y manual del fabricante (se guardan en media/, fuera de lo público).
    foto = models.ImageField(upload_to="activos/", blank=True)
    manual = models.FileField(upload_to="manuales/", blank=True)  # Manual en PDF (carpeta privada)
    version_manual = models.CharField(max_length=20, blank=True)  # Versión del manual

    # Pauta preventiva (RQ-06): ej. 10.000 km con aviso a 9.500 km, o 250 h con aviso a 200 h
    unidad = models.CharField("Unidad de uso", max_length=2, choices=UNIDADES, default="km")
    # Km u horas actuales del equipo.
    # ¿POR QUÉ ASÍ? Entero positivo: km y horas de uso nunca son negativos ni llevan decimales en los equipos de EMSE.
    # La base misma rechaza un negativo, aunque alguien se salte el formulario.
    lectura_actual = models.PositiveIntegerField(default=0)
    # Cada cuánto toca mantención (ej. 10.000 km).
    intervalo = models.PositiveIntegerField("Intervalo de mantención", default=10000)
    # A cuánto avisar antes (ej. 9.500 km).
    umbral_aviso = models.PositiveIntegerField("Aviso al recorrer", default=9500)
    # Km u horas cuando se hizo la última mantención (desde ahí se cuenta).
    ultima_mantencion_en = models.PositiveIntegerField("Lectura de la última mantención", default=0)

    # Conecta las consultas reutilizables de ActivoQuerySet (con_aviso, etc.).
    objects = ActivoQuerySet.as_manager()

    # ¿POR QUÉ ASÍ? ordering por código porque así se buscan los equipos en faena (por patente).
    class Meta:  # Configuración de la tabla
        ordering = ["codigo"]  # Orden por código
        # RESTRICCIÓN EN LA BASE DE DATOS: el umbral de aviso no puede ser mayor que el intervalo (ej. aviso 11.000 con intervalo 10.000).
        constraints = [
            # ¿POR QUÉ ASÍ? La regla también va en la base de datos (no solo en el formulario): si un script o el admin
            # intentan guardar un dato inválido, la base lo rechaza igual. Es la 'última línea de defensa'.
            models.CheckConstraint(condition=Q(umbral_aviso__lte=F("intervalo")), name="umbral_no_supera_intervalo"),
        ]

    # ¿POR QUÉ ASÍ? Se muestra 'Camioneta CM-01': nombre + patente, que es como la gente identifica el equipo.
    def __str__(self):  # Cómo se muestra
        return f"{self.nombre} {self.codigo}"  # 'Camioneta CM-01'

    # Antes de guardar, la patente se limpia de espacios y queda en MAYÚSCULAS (así 'cm-01' y 'CM-01' son la misma).
    # CONCEPTO · save(): se puede reescribir para hacer algo justo antes o después de guardar; siempre se llama a
    #   super().save() para que Django guarde de verdad.
    # ¿POR QUÉ ASÍ? La patente se normaliza en save() (y no solo en el formulario) para que TODOS los caminos que
    # guardan un equipo (formulario, comando de carga, pruebas) la dejen igual. Así unique=True detecta 'cm-01' y
    # 'CM-01' como la misma.
    def save(self, *args, **kwargs):
        # El código se guarda sin espacios y en mayúscula (no hay 'cm-01' y 'CM-01' duplicados)
        self.codigo = (self.codigo or "").strip().upper()
        super().save(*args, **kwargs)  # Guarda

    # Km en que toca la próxima mantención = última + intervalo.
    # ¿POR QUÉ ASÍ? Se CALCULA (@property) y no se guarda como columna: si se guardara, habría que acordarse de
    # actualizarla cada vez que cambie el intervalo o la última mantención, y podría quedar desfasada.
    @property
    def proxima_mantencion(self):
        return self.ultima_mantencion_en + self.intervalo  # Lectura en que toca la próxima mantención

    # Km en que se avisa = última + umbral.
    # ¿POR QUÉ ASÍ? Igual que proxima_mantencion: calculado al momento para que nunca quede desactualizado.
    @property
    def proximo_aviso(self):
        return self.ultima_mantencion_en + self.umbral_aviso  # Lectura en que se empieza a avisar

    # ¿Ya llegó al aviso? (km actual >= km de aviso)
    # ¿POR QUÉ ASÍ? Regla de aviso con >= (mayor o igual): a los 9.500 km exactos ya se avisa (prueba PR04b). Con > se
    # perdería el caso exacto.
    @property
    def requiere_aviso(self):
        return self.lectura_actual >= self.proximo_aviso  # ¿Ya llegó al aviso?

    # ¿Tiene una OT preventiva sin cerrar? (si ya se calculó en la consulta, usa ese valor)
    # ¿POR QUÉ ASÍ? Si la consulta ya trajo el dato (con_ot_preventiva_abierta), se usa ese valor; si no, se pregunta
    # a la base. Así la misma propiedad sirve en una lista grande (rápida) y en un equipo suelto.
    @property
    def tiene_ot_preventiva_abierta(self):
        if hasattr(self, "_ot_preventiva_abierta"):  # Si la consulta ya lo calculó (con_ot_preventiva_abierta)...
            return self._ot_preventiva_abierta  # ...se usa ese valor (sin otra consulta)
        return self.ordenes.filter(tipo="preventiva").exclude(estado="cerrada").exists()  # Si no, se pregunta a la base

    # ¿Tiene alguna OT sin cerrar?
    # ¿POR QUÉ ASÍ? .exists() es la consulta más liviana posible: la base responde apenas encuentra una fila, sin
    # contar todas.
    @property
    def tiene_ot_abierta(self):
        return self.ordenes.exclude(estado="cerrada").exists()  # ¿Tiene alguna OT abierta?

    # Documentos exigidos que el equipo NO tiene aprobados y vigentes en esas fechas.
    # ¿POR QUÉ ASÍ? Se revisa que el documento cubra TODO el rango desde-hasta (emisión <= desde y vencimiento >=
    # hasta), no solo hoy: asignar un equipo por un mes con la revisión técnica venciendo a mitad de mes no debe
    # permitirse (RQ-11). Devuelve la lista de lo que falta para poder decirle al usuario QUÉ documento falta, no solo
    # 'no se puede'.
    def documentos_faltantes(self, desde=None, hasta=None):
        """Tipos de documento exigidos que no están aprobados y vigentes entre `desde` y `hasta` (RQ-11)."""
        desde = desde or timezone.localdate()  # Si no se indica, hoy
        hasta = hasta or desde  # Si no se indica, el mismo día
        faltan = []  # Lista de documentos que faltan
        # Por cada documento que exige su tipo de equipo...
        for tipo_doc in self.tipo.documentos_exigidos.filter(activo=True):
            # ...¿hay uno aprobado y vigente en todo el rango de fechas?
            ok = self.documentos.filter(
                tipo=tipo_doc, estado="aprobado", fecha_emision__lte=desde, fecha_vencimiento__gte=hasta
            ).exists()
            if not ok:  # Si no hay...
                # Si no, se agrega a la lista de faltantes.
                faltan.append(tipo_doc.nombre)
        return faltan  # Devuelve lo que falta

    # CALCULA EL ESTADO DEL EQUIPO con UNA sola regla, en orden de prioridad:
    # OT esperando repuesto -> Detenido; otra OT abierta -> En mantención; faltan documentos -> Bloqueado; si no -> Disponible.
    # ¿POR QUÉ ASÍ? El estado (disponible, en mantención, detenido) se CALCULA a partir de las OT y avisos, no se escribe
    # a mano: así nunca queda un equipo 'disponible' que en realidad tiene una OT abierta por falla.
    def recalcular_estado(self, guardar=True):
        """Una sola regla para el estado: OT abierta > documentación > disponible. «Dado de baja» no cambia."""
        # Un equipo dado de baja no cambia de estado.
        if self.estado == "baja":
            return self.estado  # Dado de baja: no cambia
        abiertas = self.ordenes.exclude(estado="cerrada")  # OT no cerradas
        if abiertas.filter(estado="espera").exists():  # Si alguna espera repuesto...
            nuevo = "detenido"  # ...detenido
        elif abiertas.exists():  # Si hay otra abierta...
            nuevo = "mantencion"  # ...en mantención
        elif self.documentos_faltantes():  # Si faltan documentos...
            nuevo = "bloqueado"  # ...bloqueado
        else:
            nuevo = "disponible"  # Si no, disponible
        # Solo guarda si el estado cambió.
        if nuevo != self.estado:
            self.estado = nuevo  # Si cambió, se actualiza
            if guardar:  # Si se pidió guardar...
                self.save(update_fields=["estado"])  # ...guarda solo el estado
        return nuevo  # Devuelve el estado calculado

    # Asignación vigente del equipo para una fecha (hoy por defecto).
    # ¿POR QUÉ ASÍ? El contrato vigente se obtiene de las asignaciones por fecha (y no del campo contrato) porque la
    # asignación tiene fechas de inicio y término; select_related trae el contrato en la misma consulta.
    def asignacion_vigente(self, fecha=None):
        fecha = fecha or timezone.localdate()  # Si no se indica, hoy
        # La asignación vigente en esa fecha (o None)
        return self.asignaciones.filter(estado="vigente", desde__lte=fecha, hasta__gte=fecha).select_related("contrato").first()


# TABLA Lectura: cada reporte de entrega del operador (km/horas, condición, observaciones).
# ¿POR QUÉ ASÍ? Cada lectura es un registro nuevo (historial) y no se pisa un solo campo: así la hoja de vida muestra
# quién reportó qué y cuándo, y se puede auditar. El valor vigente se copia en Activo.lectura_actual para consultarlo rápido.
class Lectura(models.Model):
    """Reporte de entrega: lectura de km/horómetro + condición del equipo (RQ-17)."""

    # Condiciones posibles del equipo al entregarlo.
    CONDICIONES = [
        ("operativo", "Operativo"),
        ("observaciones", "Con observaciones"),
        ("falla", "Con falla"),
    ]

    # Equipo al que pertenece. PROTECT: no se puede borrar un equipo que tiene lecturas (se conserva el historial).
    activo = models.ForeignKey(Activo, on_delete=models.PROTECT, related_name="lecturas")
    # Km u horas anotados.
    valor = models.PositiveIntegerField("Kilometraje / horómetro")
    # Condición informada por el operador
    condicion = models.CharField(max_length=20, choices=CONDICIONES, default="operativo")
    observaciones = models.TextField(blank=True)  # Observaciones
    # Por qué la lectura es menor que la anterior (obligatoria en ese caso, lo revisa forms.py).
    justificacion = models.CharField(
        max_length=200, blank=True, help_text="Obligatoria si la lectura es menor a la vigente."
    )
    reporta_falla = models.BooleanField(default=False)  # ¿Marcó 'reportar falla'?
    # Resultado de la revisión de entrega (neumáticos, luces...) guardado como JSON.
    checklist = models.JSONField("Revisión de entrega", default=dict, blank=True)
    # Identificador único del envío: si llega dos veces, la base de datos rechaza el duplicado.
    uuid_envio = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    # Quién hizo el reporte.
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    # Cuándo; db_index acelera las búsquedas por fecha.
    fecha = models.DateTimeField(default=timezone.now, db_index=True)

    # ¿POR QUÉ ASÍ? Las lecturas más nuevas primero: en la hoja de vida lo que interesa es el último reporte.
    class Meta:  # Configuración de la tabla
        # Las más nuevas primero.
        ordering = ["-fecha"]

    # ¿POR QUÉ ASÍ? Se muestra 'CM-01 - 9620 km' con la unidad del equipo, porque una grúa se mide en horas.
    def __str__(self):  # Cómo se muestra
        return f"{self.activo.codigo} - {self.valor} {self.activo.unidad}"  # 'CM-01 - 9620 km'

    # Día de la jornada (fecha en hora de Chile).
    # ¿POR QUÉ ASÍ? La jornada se calcula en hora de Chile con timezone.localdate(): la base guarda en UTC y un
    # reporte de las 22:00 en Chile ya es el día siguiente en UTC. Sin esto, el control 'un reporte por jornada'
    # fallaría de noche.
    @property
    def jornada(self):
        return timezone.localdate(self.fecha)  # Día de la lectura en hora de Chile


# TABLA FotoLectura: fotos adjuntas a un reporte. CASCADE: si se borra la lectura, se borran sus fotos.
# ¿POR QUÉ ASÍ? Tabla aparte para las fotos (uno a muchos) porque un reporte puede tener de 0 a 5 fotos.
# upload_to='reportes/' deja las fotos en una carpeta privada que solo se entrega con enlace firmado (Proxy).
class FotoLectura(models.Model):
    # ¿POR QUÉ ASÍ? CASCADE aquí sí: una foto no tiene sentido sin su reporte. Las fotos van en una tabla aparte (y no
    # foto1, foto2... en Lectura) porque la cantidad varía de 0 a 5.
    lectura = models.ForeignKey(Lectura, on_delete=models.CASCADE, related_name="fotos")
    imagen = models.ImageField(upload_to="reportes/")  # La foto (carpeta privada)


# ---------------------------------------------------------------------------
# Documentos y control HSEQ (RQ-09 a RQ-12)
# ---------------------------------------------------------------------------
# TABLA DocumentoEquipo: documentos de cada equipo, con su revisión por HSEQ.
# ¿POR QUÉ ASÍ? Cada documento tiene estado propio (pendiente, aprobado, observado, rechazado) porque HSEQ debe
# revisarlo antes de que cuente: subir un archivo no basta para habilitar el equipo (RQ-10). PROTECT en los usuarios:
# no se puede borrar a quien subió o revisó un documento, para no perder la trazabilidad.
class DocumentoEquipo(models.Model):
    # Estados de la revisión.
    ESTADOS = [
        ("pendiente", "Pendiente de revisión"),
        ("aprobado", "Aprobado"),
        ("observado", "Observado"),
        ("rechazado", "Rechazado"),
    ]
    # Equipo (PROTECT: no se borra con documentos)
    activo = models.ForeignKey(Activo, on_delete=models.PROTECT, related_name="documentos")
    tipo = models.ForeignKey(TipoDocumento, on_delete=models.PROTECT, related_name="documentos")  # Tipo de documento
    # Archivo subido (se guarda en media/documentos/, fuera de lo público).
    archivo = models.FileField(upload_to="documentos/")
    # Fechas de emisión y vencimiento: el documento solo vale entre esas fechas.
    fecha_emision = models.DateField("Fecha de emisión")
    fecha_vencimiento = models.DateField("Fecha de vencimiento")  # Fecha de vencimiento
    # Todo documento nuevo parte 'pendiente' hasta que HSEQ lo revise.
    estado = models.CharField(max_length=12, choices=ESTADOS, default="pendiente")
    motivo = models.TextField("Motivo de la revisión", blank=True)  # Motivo si se observa o rechaza
    # Quién lo subió y cuándo; quién lo revisó y cuándo (trazabilidad).
    subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    subido_en = models.DateTimeField(auto_now_add=True)  # Fecha de subida (automática)
    # Quién lo revisó (HSEQ)
    revisado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    revisado_en = models.DateTimeField(null=True, blank=True)  # Cuándo

    # ¿POR QUÉ ASÍ? Permiso propio 'revisar_documentoequipo' (además de ver, crear, editar) para que SOLO HSEQ
    # apruebe. Y una restricción en la base: vencimiento no anterior a emisión, aunque alguien se salte el formulario.
    class Meta:  # Configuración de la tabla
        ordering = ["-subido_en"]  # Más recientes primero
        verbose_name = "documento de equipo"  # Singular
        verbose_name_plural = "documentos de equipos"  # Plural
        # Permiso propio: solo quien lo tenga (HSEQ) puede revisar documentos.
        permissions = [("revisar_documentoequipo", "Puede aprobar, observar o rechazar documentos (HSEQ)")]
        # RESTRICCIÓN EN LA BASE DE DATOS: la fecha de vencimiento no puede ser anterior a la de emisión.
        constraints = [
            models.CheckConstraint(
                # ¿POR QUÉ ASÍ? Además del formulario, la base impide un vencimiento anterior a la emisión (mismo criterio: última defensa).
                condition=Q(fecha_vencimiento__gte=F("fecha_emision")), name="vencimiento_posterior_a_emision"
            ),
        ]

    # ¿POR QUÉ ASÍ? Tipo + patente: 'Revisión técnica · CM-01' identifica el documento sin abrirlo.
    def __str__(self):  # Cómo se muestra
        return f"{self.tipo} · {self.activo.codigo}"  # 'Revisión técnica · CM-01'

    # ¿Ya venció?
    # ¿POR QUÉ ASÍ? Se calcula comparando con la fecha de HOY en cada consulta: un campo 'vencido' guardado quedaría
    # desactualizado al día siguiente.
    @property
    def vencido(self):
        return self.fecha_vencimiento < timezone.localdate()  # ¿La fecha ya pasó?

    # Cuántos días le quedan.
    # ¿POR QUÉ ASÍ? Días restantes para mostrar 'vence en 12 días' y ordenar por urgencia en el panel de HSEQ.
    @property
    def dias_para_vencer(self):
        return (self.fecha_vencimiento - timezone.localdate()).days  # Días que faltan para vencer


# TABLA RevisionDocumento: historial de cada revisión de HSEQ. Cada revisión es una fila nueva; nunca se sobrescribe.
# ¿POR QUÉ ASÍ? Cada revisión es una fila nueva y nunca se sobrescribe: si HSEQ primero observa y luego aprueba,
# quedan las dos decisiones con su motivo, usuario y fecha (auditable).
class RevisionDocumento(models.Model):
    """Historial de cada revisión HSEQ (no se sobrescribe)."""

    documento = models.ForeignKey(DocumentoEquipo, on_delete=models.CASCADE, related_name="revisiones")  # Documento revisado
    estado = models.CharField(max_length=12, choices=DocumentoEquipo.ESTADOS)  # Resultado de la revisión
    motivo = models.TextField()  # Motivo
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")  # Quién revisó
    fecha = models.DateTimeField(auto_now_add=True)  # Cuándo (automático)

    # ¿POR QUÉ ASÍ? La revisión más reciente primero.
    class Meta:  # Configuración de la tabla
        ordering = ["-fecha"]  # Más recientes primero


# ---------------------------------------------------------------------------
# Asignación de equipos a contratos (RQ-15, RQ-16)
# ---------------------------------------------------------------------------
# TABLA Asignacion: qué equipo trabaja en qué contrato, desde qué fecha hasta qué fecha.
# ¿POR QUÉ ASÍ? Asignación con fechas 'desde/hasta' y no solo un campo contrato en el equipo: así queda la historia de
# en qué contrato estuvo cada equipo y se pueden planificar asignaciones futuras sin pisar la actual.
class Asignacion(models.Model):
    ESTADOS = [("vigente", "Vigente"), ("suspendida", "Suspendida")]  # Estados posibles
    # Equipo y contrato asignados.
    activo = models.ForeignKey(Activo, on_delete=models.PROTECT, related_name="asignaciones")
    contrato = models.ForeignKey(Contrato, on_delete=models.PROTECT, related_name="asignaciones")  # Contrato
    # Rango de fechas.
    desde = models.DateField()
    hasta = models.DateField()  # Hasta qué fecha
    # Vigente o suspendida.
    estado = models.CharField(max_length=12, choices=ESTADOS, default="vigente")
    motivo_suspension = models.CharField("Motivo de suspensión", max_length=200, blank=True)  # Motivo si se suspendió
    creada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")  # Quién la creó
    creada = models.DateTimeField(auto_now_add=True)  # Cuándo (automático)

    # ¿POR QUÉ ASÍ? Restricción en la base: 'hasta' >= 'desde'. Además, la migración 0007 agrega un control en la base
    # para que dos asignaciones vigentes del mismo equipo no se crucen en fechas (aunque dos personas asignen al mismo
    # tiempo).
    class Meta:  # Configuración de la tabla
        ordering = ["-desde"]  # Más recientes primero
        verbose_name = "asignación"  # Singular
        verbose_name_plural = "asignaciones"  # Plural
        # Restricciones en la base
        constraints = [
            # RESTRICCIÓN EN LA BASE DE DATOS: 'hasta' no puede ser antes que 'desde'.
            models.CheckConstraint(condition=Q(hasta__gte=F("desde")), name="asignacion_rango_valido"),
        ]
        # El no solapamiento lo garantiza la base de datos (trigger en SQLite / EXCLUDE en PostgreSQL),
        # migración 0006: así se cumple aunque dos solicitudes lleguen al mismo tiempo (RQ-16).

    # ¿POR QUÉ ASÍ? El texto incluye fechas en formato chileno (dd-mm-aaaa) para leerlo tal cual en listas y
    # auditoría.
    def __str__(self):  # Cómo se muestra
        # 'CM-01 → Faena Norte (01-12-2026 a 31-12-2026)'
        return f"{self.activo.codigo} → {self.contrato.denominacion} ({self.desde:%d-%m-%Y} a {self.hasta:%d-%m-%Y})"


# ---------------------------------------------------------------------------
# Órdenes de trabajo y costos (RQ-19 a RQ-21)
# ---------------------------------------------------------------------------
# TABLA OrdenTrabajo (OT): una mantención preventiva o correctiva de un equipo.
# ¿POR QUÉ ASÍ? Una sola tabla para preventivas y correctivas (campo 'tipo'): comparten estados, costos, responsables
# y evidencias. Dos tablas duplicarían todo. PROTECT en contrato y responsable: no se puede borrar un contrato o una
# persona que tenga OT, para no perder a quién se cobró y quién trabajó. El contrato se congela al abrir la OT (no
# cambia si el equipo se reasigna).
class OrdenTrabajo(models.Model):
    # Tipos: preventiva (por kilometraje) o correctiva (por falla).
    TIPOS = [("preventiva", "Preventiva"), ("correctiva", "Correctiva")]
    # Estados por los que pasa una OT.
    ESTADOS = [
        ("abierta", "Abierta"),
        ("ejecucion", "En ejecución"),
        ("espera", "Esperando repuesto"),
        ("cerrada", "Cerrada"),
    ]

    # Equipo al que se le hace la mantención.
    activo = models.ForeignKey(Activo, on_delete=models.PROTECT, related_name="ordenes")
    # Contrato al que se imputa el costo: el que tenía el equipo al abrir la OT (no cambia si se reasigna)
    contrato = models.ForeignKey(Contrato, on_delete=models.PROTECT, null=True, blank=True, related_name="ordenes")
    # Tipo de OT; por defecto correctiva.
    tipo = models.CharField(max_length=20, choices=TIPOS, default="correctiva")
    estado = models.CharField(max_length=20, choices=ESTADOS, default="abierta")  # Estado de la OT
    # Persona de Mantenimiento a cargo.
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="ot_responsable"
    )
    # Costo estimado al abrir (después no se puede cambiar, lo bloquea forms.py).
    costo_estimado = models.PositiveIntegerField("Costo estimado al abrir", null=True, blank=True)
    fecha_inicio = models.DateField(null=True, blank=True)  # Inicio del trabajo
    fecha_termino = models.DateField(null=True, blank=True)  # Término del trabajo
    # Qué se detectó y qué se hizo.
    diagnostico = models.TextField(blank=True)
    trabajos_realizados = models.TextField(blank=True)  # Lo que se hizo
    # Km u horas del equipo al cerrar (desde ahí se cuenta la próxima mantención).
    lectura_al_cierre = models.PositiveIntegerField(null=True, blank=True)
    # Si la OT nació de un reporte con falla, aquí queda cuál fue.
    lectura_origen = models.ForeignKey(
        Lectura, on_delete=models.SET_NULL, null=True, blank=True, related_name="ordenes_generadas"
    )
    # Fecha de creación (automática) y de última modificación (automática).
    creada = models.DateTimeField(auto_now_add=True)
    modificada = models.DateTimeField(auto_now=True)  # Última modificación (automática)
    # Quién la modificó por última vez.
    modificada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    # Conecta las consultas reutilizables de OrdenTrabajoQuerySet (abiertas, con_costos).
    objects = OrdenTrabajoQuerySet.as_manager()

    # ¿POR QUÉ ASÍ? Permisos propios para las acciones sensibles (cerrar OT, aprobar costo) porque los permisos
    # estándar de Django (ver/crear/editar/borrar) no alcanzan: Bodega puede EDITAR una OT pero no CERRARLA.
    class Meta:  # Configuración de la tabla
        ordering = ["-creada", "-pk"]  # Más recientes primero
        # Permisos propios: cerrar OT (Mantenimiento) y aprobar costos (Administrador).
        permissions = [
            ("cerrar_ordentrabajo", "Puede validar y cerrar órdenes de trabajo"),
            ("aprobar_costo_ordentrabajo", "Puede aprobar u observar un costo que supera lo estimado"),
        ]
        # RESTRICCIÓN EN LA BASE DE DATOS:
        constraints = [
            # RQ-19: nunca dos OT preventivas abiertas del mismo equipo (también a nivel de base de datos)
            models.UniqueConstraint(
                # ¿POR QUÉ ASÍ? Restricción en la base y no solo un 'if' en la vista: si dos personas aprietan 'crear OT preventiva' al
                # mismo tiempo, el 'if' de ambas ve 'no hay OT' y crearían dos. La base de datos solo deja pasar una.
                fields=["activo"], condition=Q(tipo="preventiva") & ~Q(estado="cerrada"),
                name="una_ot_preventiva_abierta_por_equipo",
            ),
        ]

    # ¿POR QUÉ ASÍ? El número visible es 'OT-0001' (número + ceros) porque así lo usa la empresa en papel y en
    # conversación.
    def __str__(self):  # Cómo se muestra
        return self.numero  # 'OT-0001'

    # Al crear la OT, se le asigna el contrato que el equipo tiene ESE día (aunque después se reasigne).
    # ¿POR QUÉ ASÍ? El contrato se asigna en save() solo al CREAR la OT (_state.adding): queda fijo el contrato al que
    # se imputa el costo, aunque después el equipo pase a otra faena. Si se recalculara en cada guardado, los costos
    # 'se moverían' de contrato.
    def save(self, *args, **kwargs):
        # _state.adding = es una OT nueva (no una modificación).
        if self._state.adding and self.contrato_id is None and self.activo_id:
            asignacion = self.activo.asignacion_vigente()  # Asignación vigente del equipo
            # Contrato de esa asignación (o el del equipo)
            self.contrato = asignacion.contrato if asignacion else self.activo.contrato
        super().save(*args, **kwargs)  # Guarda

    # Número visible de la OT: OT-0001, OT-0002...
    # ¿POR QUÉ ASÍ? El número OT-0001 se calcula a partir del id y no se guarda aparte: nunca se repite ni se salta,
    # y no hay que preocuparse de dos OT creadas al mismo tiempo pidiendo 'el siguiente número'.
    @property
    def numero(self):
        return f"OT-{self.pk:04d}"  # Número con 4 dígitos a partir del id

    # ¿Está cerrada?
    # ¿POR QUÉ ASÍ? Propiedad corta para escribir 'if ot.cerrada' en vistas y plantillas en vez de comparar textos en
    # cada lugar (menos errores de tipeo).
    @property
    def cerrada(self):
        return self.estado == "cerrada"  # ¿Está cerrada?

    # Suma de costos previstos de sus ítems.
    # ¿POR QUÉ ASÍ? Usa el valor ya calculado por con_costos() si existe (lista rápida); si no, suma en la base con
    # aggregate. 'or 0' porque una OT sin ítems da None en la suma.
    @property
    def total_previsto(self):
        if hasattr(self, "_total_previsto"):  # Si ya viene calculado (con_costos)...
            return self._total_previsto or 0  # ...se usa
        return self.items.aggregate(t=Sum("costo_previsto"))["t"] or 0  # Si no, suma en la base

    # Suma de costos reales informados.
    # ¿POR QUÉ ASÍ? Suma solo costos reales informados. No se usa como total final si falta algún ítem (ver
    # costo_completo): informar un total parcial como si fuera completo hacía parecer un 'ahorro' (defecto DEF-03 de
    # la v1.0).
    @property
    def total_real(self):
        """Suma solo los costos reales informados. Ver costo_completo antes de usarlo como total."""
        if hasattr(self, "_total_real"):  # Si ya viene calculado...
            return self._total_real or 0  # ...se usa
        return self.items.aggregate(t=Sum("costo_real"))["t"] or 0  # Si no, suma en la base

    # Cuántos ítems todavía no tienen costo real.
    # ¿POR QUÉ ASÍ? Cuenta los ítems sin costo real para advertir 'costo incompleto' en la OT y en la hoja de vida.
    @property
    def items_sin_costo_real(self):
        if hasattr(self, "_sin_costo"):  # Si ya viene calculado...
            return self._sin_costo  # ...se usa
        return self.items.filter(costo_real__isnull=True).count()  # Si no, cuenta en la base

    # ¿Todos los ítems tienen costo real?
    # ¿POR QUÉ ASÍ? Propiedad explícita para que las plantillas y el cierre pregunten una sola cosa: '¿está completo
    # el costo?'.
    @property
    def costo_completo(self):
        """True si todos los ítems tienen costo real (DEF-03)."""
        return self.items_sin_costo_real == 0  # ¿Todos los ítems tienen costo real?

    # Diferencia real - previsto (solo si los costos están completos).
    # ¿POR QUÉ ASÍ? Devuelve None (no 0) si faltan costos: 0 diría 'se gastó exactamente lo previsto', lo cual sería
    # falso.
    @property
    def diferencia(self):
        if not self.costo_completo:  # Si falta algún costo real...
            return None  # ...no se puede calcular la diferencia
        return self.total_real - self.total_previsto  # Real menos previsto

    # DESGLOSE DE COSTOS de la OT: T1 a T4, T5 = 12 % y total.
    # ¿POR QUÉ ASÍ? El desglose sigue las categorías de EMSE (T1 a T4 + T5 = 12 % variable). Si falta un costo real,
    # el total es None (incompleto) en vez de un número parcial. Se calcula en un solo lugar para que OT, hoja de vida
    # y panel muestren lo mismo.
    def costos_por_categoria(self):
        """Desglose T1-T4 (costo real), T5 = 12 % y total. Si falta un costo real, el total es None (incompleto)."""
        items = list(self.items.all())  # Ítems de la OT
        filas = []  # Filas del resumen
        # Suma el costo real por cada categoría T1..T4.
        for clave, nombre in CATEGORIAS_COSTO:
            # Suma del costo real de esa categoría
            filas.append((nombre, sum(i.costo_real or 0 for i in items if i.categoria == clave)))
        # Subtotal T1..T4.
        subtotal = sum(m for _, m in filas)
        # T5 = 12 % del subtotal.
        variable = round(subtotal * TASA_COSTO_VARIABLE)
        filas.append(("T5 Costo variable (utilities y viajes, 12 %)", variable))  # Fila del 12 % variable
        # ¿Hay costos reales para todos los ítems?
        completo = all(i.costo_real is not None for i in items)
        # Si falta alguno, el total es None (se muestra 'Incompleto' para no mostrar una suma engañosa).
        return {"filas": filas, "total": subtotal + variable if completo else None,
                "pendientes": sum(1 for i in items if i.costo_real is None)}

    # Total T1..T5 (o None si está incompleto).
    # ¿POR QUÉ ASÍ? Atajo de lectura para plantillas y reglas: el total oficial de la OT es T1..T5.
    @property
    def total_con_t5(self):
        """Total T1-T5. None mientras falte un costo real."""
        return self.costos_por_categoria()["total"]  # Total con el 12 %

    # ¿El total real supera en más de 15 % al estimado? (regla de EMSE para pedir aprobación)
    # ¿POR QUÉ ASÍ? Regla del 15 % (RQ-21) en el modelo y no en la vista: así se aplica igual en la pantalla, en el
    # cierre y en las pruebas. Si no hay total completo o estimado, no se compara (el formulario exige estimado al
    # cerrar, v2.2).
    @property
    def supera_estimado(self):
        total = self.total_con_t5  # Total real
        # Sin total completo o sin estimado, no se puede comparar.
        if total is None or not self.costo_estimado:
            return False  # No se puede comparar: no se pide aprobación todavía
        # Ejemplo: estimado 100.000 -> se pide aprobación si el total pasa de 115.000.
        return total > self.costo_estimado * (1 + MARGEN_APROBACION)

    # Aprobación ya otorgada que cubre el total actual (si el total sube después, hay que volver a aprobar).
    # ¿POR QUÉ ASÍ? La aprobación solo 'vale' si cubre el total ACTUAL (monto_real >= total): si después se agregan
    # más costos, hay que volver a pedir aprobación. Así no se aprueba un monto y se gasta otro.
    def aprobacion_vigente(self):
        """Aprobación de administración que cubre el total actual."""
        # Aprobación que cubre el total actual (si el total sube después, ya no sirve)
        return self.aprobaciones.filter(estado="aprobada", monto_real__gte=self.total_con_t5 or 0).first()

    # Días que estuvo detenido el equipo por esta OT.
    # ¿POR QUÉ ASÍ? Días detenido se calcula de las fechas de la OT para el indicador de disponibilidad; None si falta
    # una fecha (no se inventa un número).
    @property
    def dias_detenido(self):
        if self.fecha_inicio and self.fecha_termino:  # Si tiene inicio y término...
            return (self.fecha_termino - self.fecha_inicio).days  # ...días que duró
        return None  # Si no, no se sabe


# Categorías de costo que usa EMSE (lo que se guarda, lo que se muestra).
CATEGORIAS_COSTO = [
    ("materiales", "T1 Materiales e insumos"),
    ("repuestos", "T2 Repuestos"),
    ("terceros", "T3 Servicio de terceros"),
    ("mano_obra", "T4 Mano de obra"),
]
TASA_COSTO_VARIABLE = 0.12  # T5 = 12 % de T1 a T4
MARGEN_APROBACION = 0.15    # RQ-21: más de 15 % sobre lo estimado requiere aprobación


# TABLA ItemOT: cada repuesto, material, servicio o mano de obra de una OT, con su costo.
# ¿POR QUÉ ASÍ? Repuestos/servicios en tabla aparte (uno a muchos) y no un texto libre: así se suman los costos,
# se compara estimado vs real (regla del 15 %) y bodega puede registrar cada ítem.
class ItemOT(models.Model):
    # Estados del ítem en bodega.
    ESTADOS = [("solicitado", "Solicitado"), ("recibido", "Recibido"), ("consumido", "Consumido")]
    # Categoría T1..T4.
    categoria = models.CharField("Categoría de costo", max_length=20, choices=CATEGORIAS_COSTO, default="repuestos")

    # OT a la que pertenece. CASCADE: si se borra la OT, se borran sus ítems.
    orden = models.ForeignKey(OrdenTrabajo, on_delete=models.CASCADE, related_name="items")
    descripcion = models.CharField("Ítem", max_length=100)  # Nombre del repuesto o servicio
    proveedor = models.CharField(max_length=100, blank=True)  # Proveedor
    cantidad = models.CharField(max_length=20, default="1")  # Cantidad con unidad (ej.: '2 L', '4 un')
    # Costo previsto y costo real (el real lo completa bodega).
    costo_previsto = models.PositiveIntegerField(default=0)
    costo_real = models.PositiveIntegerField(null=True, blank=True)  # Costo real (se llena al comprar)
    estado = models.CharField(max_length=20, choices=ESTADOS, default="solicitado")  # Estado del ítem

    # ¿POR QUÉ ASÍ? Se muestra la descripción del ítem (ej. 'Filtro de aceite').
    def __str__(self):  # Cómo se muestra
        return self.descripcion  # Su descripción


# TABLA AprobacionCosto: solicitudes de aprobación cuando el costo supera el 15 %, con su historial.
# ¿POR QUÉ ASÍ? La aprobación queda como registro propio (quién pidió, quién aprobó, montos) y no como un simple
# 'sí/no' en la OT: la empresa necesita saber quién autorizó gastar más de lo presupuestado.
class AprobacionCosto(models.Model):
    """Historial de aprobaciones de costo que supera en más de 15 % lo estimado (RQ-21)."""

    ESTADOS = [("pendiente", "Pendiente"), ("aprobada", "Aprobada"), ("observada", "Observada")]  # Estados posibles
    # OT (CASCADE: es parte de la OT)
    orden = models.ForeignKey(OrdenTrabajo, on_delete=models.CASCADE, related_name="aprobaciones")
    # Monto estimado y monto real al momento de pedir la aprobación.
    monto_estimado = models.PositiveIntegerField()
    monto_real = models.PositiveIntegerField()  # Monto real
    estado = models.CharField(max_length=10, choices=ESTADOS, default="pendiente")  # Estado
    motivo = models.TextField(blank=True)  # Motivo
    # Quién la pidió y cuándo; quién la resolvió y cuándo.
    solicitada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    solicitada_en = models.DateTimeField(auto_now_add=True)  # Cuándo se pidió
    # Quién resolvió
    resuelta_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    resuelta_en = models.DateTimeField(null=True, blank=True)  # Cuándo

    # ¿POR QUÉ ASÍ? La solicitud más reciente primero.
    class Meta:  # Configuración de la tabla
        ordering = ["-solicitada_en"]  # Más recientes primero

    # Cuánto por ciento se pasó del estimado (ej. 22,5 %).
    # ¿POR QUÉ ASÍ? Se guarda el monto estimado y el real en la aprobación (foto del momento) y se calcula el %, para
    # que el Administrador vea 'se pasó 22,5 %' al decidir.
    @property
    def porcentaje_sobre(self):
        if not self.monto_estimado:  # Si no hay estimado...
            return None  # ...no se puede calcular
        # Porcentaje de diferencia con 1 decimal
        return round(100 * (self.monto_real - self.monto_estimado) / self.monto_estimado, 1)


# TABLA EvidenciaOT: fotos de evidencia del trabajo hecho en una OT.
# ¿POR QUÉ ASÍ? Evidencias en tabla aparte (0 a 5 fotos por OT) y en carpeta privada 'evidencias/'. CASCADE porque una
# foto de evidencia no tiene sentido sin su OT.
class EvidenciaOT(models.Model):
    # OT (CASCADE: es parte de la OT)
    orden = models.ForeignKey(OrdenTrabajo, on_delete=models.CASCADE, related_name="evidencias")
    imagen = models.ImageField(upload_to="evidencias/")  # La foto (carpeta privada)


# ---------------------------------------------------------------------------
# Avisos dentro de la plataforma (el correo los complementa, RQ-23)
# ---------------------------------------------------------------------------
# TABLA Aviso: notificaciones que el usuario ve dentro de la plataforma (además del correo).
# ¿POR QUÉ ASÍ? Avisos guardados en la base (además del correo): el correo puede no llegar o ir a spam, y en la
# plataforma el usuario siempre ve sus avisos pendientes. Los 8 eventos son una lista cerrada para poder filtrarlos y
# contarlos.
class Aviso(models.Model):
    # Los 8 eventos que generan aviso.
    EVENTOS = [
        (1, "Umbral de aviso preventivo"),
        (2, "Reporte de entrega con falla"),
        (3, "Jornada sin reporte de entrega"),
        (4, "Asignación nueva o suspendida"),
        (5, "Costo de OT sobre lo estimado"),
        (6, "OT cerrada"),
        (7, "Documento observado, rechazado, por vencer o vencido"),
        (8, "Cuenta: contraseña o correo"),
        (9, "Mensaje de un usuario"),  # v2.3: aviso escrito por una persona (no por el sistema)
    ]
    # v2.3: a quién iba dirigido el aviso. Sirve para separar los avisos en la página y en los paneles.
    # ¿POR QUÉ ASÍ? Cada aviso sigue siendo UNA fila por destinatario (así cada persona marca leído o importante el suyo),
    # pero se guarda además el ALCANCE con que se envió: a una persona, a una faena (contrato) o a un rol. Así se puede
    # filtrar «lo de mi faena» o «lo enviado a todo Mantenimiento» sin adivinarlo por el texto.
    # Alternativa descartada: una tabla Mensaje + tabla de destinatarios; es más normalizado, pero obliga a cambiar todos
    # los avisos automáticos que ya funcionan y sus pruebas, para un prototipo.
    ALCANCES = [("sistema", "Sistema"), ("persona", "Persona"), ("faena", "Faena / contrato"), ("rol", "Rol")]
    # A quién va el aviso.
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="avisos")
    evento = models.PositiveSmallIntegerField(choices=EVENTOS)  # Tipo de evento (1 a 8)
    titulo = models.CharField(max_length=150)  # Título
    texto = models.TextField(blank=True)  # Texto
    url = models.CharField(max_length=300, blank=True)  # Enlace a la página relacionada
    # Clave única del aviso, para no repetir el mismo (ej. 'umbral-5-10000').
    clave = models.CharField(max_length=120, blank=True, help_text="Evita repetir el mismo aviso.")
    creado = models.DateTimeField(auto_now_add=True)  # Cuándo
    # ¿Ya lo leyó?
    leido = models.BooleanField(default=False)
    # v2.3: el usuario puede marcar un aviso como importante para dejarlo en la pestaña «Importantes».
    # ¿POR QUÉ ASÍ? Un campo sí/no en el mismo aviso (y no una tabla aparte de 'favoritos'): cada aviso pertenece a UNA
    # persona, así que marcarlo importante es un dato más de ese aviso. default=False: los avisos antiguos quedan sin
    # marcar y la migración no necesita completar datos.
    importante = models.BooleanField(default=False)
    # v2.3: quién lo escribió (vacío = lo creó el sistema). SET_NULL: si se borra la cuenta, el aviso no desaparece.
    remitente = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="avisos_enviados")
    # v2.3: alcance con que se envió y, si fue a una faena o a un rol, cuál (para separar y filtrar los avisos).
    alcance = models.CharField(max_length=10, choices=ALCANCES, default="sistema")
    contrato = models.ForeignKey(Contrato, on_delete=models.SET_NULL, null=True, blank=True, related_name="avisos")
    rol_destino = models.CharField("Rol destinatario", max_length=30, blank=True)
    # ¿Se envió también por correo?
    correo_enviado = models.BooleanField(default=False)

    # ¿POR QUÉ ASÍ? Restricción única (usuario + clave): el mismo aviso (ej. 'umbral-5-10000') no se repite aunque la
    # tarea programada corra muchas veces. La base lo impide incluso si dos procesos corren al mismo tiempo.
    class Meta:  # Configuración de la tabla
        ordering = ["-creado"]  # Más recientes primero
        # Restricciones en la base
        constraints = [
            # RESTRICCIÓN EN LA BASE DE DATOS: un usuario no puede recibir dos avisos con la misma clave.
            models.UniqueConstraint(fields=["usuario", "clave"], condition=~Q(clave=""), name="aviso_unico_por_clave"),
        ]

    # ¿POR QUÉ ASÍ? Se muestra el título del aviso.
    def __str__(self):  # Cómo se muestra
        return self.titulo  # Su título


# TABLA RegistroAuditoria: quién hizo qué y cuándo. Solo se agregan filas: no se editan ni se borran desde la app.
# ¿POR QUÉ ASÍ? Tabla de auditoría propia: registra las acciones de negocio (cerrar OT, aprobar costo, cambiar rol) con
# usuario y fecha. Los logs del servidor no sirven para esto: se borran y no los puede consultar el administrador.
class RegistroAuditoria(models.Model):
    """Registro de solo inserción. No se edita ni elimina desde la aplicación."""

    # Usuario que hizo la acción (vacío si fue el sistema, por ejemplo una tarea automática).
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    fecha = models.DateTimeField(auto_now_add=True)  # Cuándo (automático, no se puede cambiar)
    # Qué hizo (ej. 'Cerrar OT'), sobre qué registro y el detalle.
    operacion = models.CharField(max_length=50)
    entidad = models.CharField(max_length=80)  # Sobre qué (OT-0001, CM-01...)
    detalle = models.TextField(blank=True)  # Detalle

    # ¿POR QUÉ ASÍ? La auditoría más reciente primero, que es lo que se consulta.
    class Meta:  # Configuración de la tabla
        ordering = ["-fecha"]  # Más recientes primero

    # ¿POR QUÉ ASÍ? Fecha, usuario (o 'Sistema' si lo hizo una tarea automática), operación y entidad: una línea
    # legible por sí sola.
    def __str__(self):  # Cómo se muestra
        # Fecha, usuario (o 'Sistema'), operación y entidad
        return f"{self.fecha:%d-%m-%Y %H:%M} {self.usuario or 'Sistema'} {self.operacion} {self.entidad}"


# Función que se llama desde las vistas para dejar constancia de una acción: auditar(usuario, "Cerrar OT", ot).
# ¿POR QUÉ ASÍ? Una sola función para auditar, llamada desde cada acción importante: así todas las entradas tienen
# el mismo formato y es fácil agregar una nueva.
def auditar(usuario, operacion, entidad, detalle=""):
    # Crea una fila nueva en la auditoría.
    RegistroAuditoria.objects.create(
        # Si no hay usuario con sesión, queda como 'Sistema'.
        usuario=usuario if usuario and usuario.is_authenticated else None,
        # El nombre del registro se corta a 80 caracteres (largo máximo de la columna).
        operacion=operacion, entidad=str(entidad)[:80], detalle=detalle,
    )

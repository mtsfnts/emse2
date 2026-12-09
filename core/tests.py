"""Pruebas automatizadas de SIGA EMSE.

Ejecutar:   python manage.py test core
Cobertura:  coverage run manage.py test core && coverage report

Cada clase indica el requerimiento (RQ/RN) y el indicador de la pauta de avance que verifica.
Los identificadores PR-xx corresponden al plan de pruebas del Informe 2.
La base de pruebas es temporal: la base db.sqlite3 del equipo no se modifica.

Ingeniería de Software (Unidad III, clase 3) · cómo se reparten las pruebas:
- Unitarias, caja blanca ........ PruebasUnitariasModelo, PruebasUnitariasFormularios
- Integración, caja gris ........ PruebasRQ16SinSolape, PruebasRQ18HoraDeCorte, PruebasRQ23Correos, PruebasRN10HoraDeChile,
                                  PruebasObserverLecturas
- Sistema funcional, caja negra . PruebasRQ01 a PruebasRQ21 (partición de equivalencia y valores límite)
- Seguridad, caja gris .......... PruebasRN04, PruebasRN05AutorizacionPorRuta, PruebasRN06Archivos, PruebasRQ22, PruebasRQ24
- Rendimiento y carga ........... PruebasRN09Rendimiento (p95 <= 2 s), PruebasRQ16Concurrencia (hilos simultáneos)
- Usabilidad .................... PruebasUsabilidad
- Revisión de entradas (v2.2) .. PruebasRevisionEntradasV22 (textos, números, fechas, archivos, roles, casos límite)
- Fotos (v2.2) .................. PruebasFotosV22 (formato JPG/PNG/WEBP, peso, medidas, máximo 5 por OT y por reporte)
- Regresión ..................... la suite completa en cada push (.github/workflows/pruebas.yml)
"""
# CÓMO LEER ESTE ARCHIVO:
# - Cada 'class Pruebas...' es un GRUPO de pruebas sobre un requisito (RQ-xx) o una regla (RN-xx).
# - Cada 'def test_...' es UNA prueba. El nombre dice qué comprueba; el comentario de arriba lo traduce.
# - self.entrar("operador") = el robot inicia sesión como ese usuario. Las claves de prueba están en CLAVE.
# - c.get(...) = abre una página; c.post(...) = envía un formulario.
# - self.assert... = 'comprueba que...'. Si una comprobación falla, la prueba sale FAIL y dice cuál.
# - Las pruebas usan una base de datos TEMPORAL: no tocan db.sqlite3.
# - Para correrlas: python manage.py test core   (una sola: python manage.py test core.tests.PruebasRQ21Cierre)
# 
# ¿POR QUÉ ASÍ? Pruebas con el TestCase de Django y no con pytest u otra herramienta: viene incluido, crea una base
# temporal para cada prueba (no toca los datos reales) y trae un navegador de prueba (Client). Se corren en cada
# push con GitHub Actions (integración continua) para detectar errores antes de entregar.
import io
import re  # Herramienta usada por las pruebas
import shutil  # Herramienta usada por las pruebas
import tempfile  # Herramienta usada por las pruebas
import threading  # Herramienta usada por las pruebas
import time  # Herramienta usada por las pruebas
import uuid  # Herramienta usada por las pruebas
from datetime import date, datetime, timedelta, timezone as dt_timezone  # Herramienta usada por las pruebas
from pathlib import Path  # Herramienta usada por las pruebas
from unittest import mock  # Herramienta usada por las pruebas

from django.conf import settings  # Herramienta usada por las pruebas
from django.contrib.auth.models import Group, User  # Herramienta usada por las pruebas
from django.contrib.auth.tokens import default_token_generator  # Herramienta usada por las pruebas
from django.contrib.sessions.models import Session  # Herramienta usada por las pruebas
from django.core import mail  # Herramienta usada por las pruebas
from django.core.cache import cache  # Herramienta usada por las pruebas
from django.core.exceptions import ValidationError  # Herramienta usada por las pruebas
from django.core.files.uploadedfile import SimpleUploadedFile  # Herramienta usada por las pruebas
from django.core.management import call_command  # Herramienta usada por las pruebas
from django.db import IntegrityError, connection, transaction  # Herramienta usada por las pruebas
from django.test import Client, TestCase, TransactionTestCase, override_settings  # Herramienta usada por las pruebas
from django.urls import reverse  # Herramienta usada por las pruebas
from django.utils import timezone  # Herramienta usada por las pruebas
from PIL import Image  # Herramienta usada por las pruebas

from . import servicios  # Herramienta usada por las pruebas
from .admin import ActivoAdminForm  # Herramienta usada por las pruebas
from .archivos import firmar  # Herramienta usada por las pruebas
from .forms import CuentaForm, OrdenTrabajoForm, ReporteEntregaForm  # Herramienta usada por las pruebas
from .management.demo_util import crear_roles, crear_tipos, pdf_ficticio  # Herramienta usada por las pruebas
# Herramienta usada por las pruebas
from .models import (
    Activo, AprobacionCosto, Asignacion, Aviso, Contrato, DocumentoEquipo, EvidenciaOT, FotoLectura, ItemOT,
    Lectura, OrdenTrabajo, PerfilUsuario, RegistroAuditoria, TipoDocumento, TipoEquipo, rol_de,
)
from .rut import normalizar_rut  # Herramienta usada por las pruebas
from .signals import lectura_registrada  # Herramienta usada por las pruebas

CLAVE = "siga1234"  # Prepara CLAVE para la prueba
MEDIA_TEMPORAL = tempfile.mkdtemp(prefix="siga_media_test_")  # Prepara MEDIA_TEMPORAL para la prueba
RAIZ = Path(settings.BASE_DIR)  # Prepara RAIZ usando Path
HOY = timezone.localdate  # Prepara HOY para la prueba


# ¿POR QUÉ ASÍ? La imagen se GENERA en memoria con Pillow en vez de guardar archivos .png en el repositorio: las
# pruebas no dependen de archivos externos y cada una recibe una imagen real (que pasa la validación de Pillow).
def imagen_png(nombre="foto.png", lado=20):  # Función de apoyo imagen_png
    buf = io.BytesIO()  # Prepara buf para la prueba
    Image.new("RGB", (lado, lado), (30, 90, 160)).save(buf, "PNG")  # Llama a Image.new
    return SimpleUploadedFile(nombre, buf.getvalue(), content_type="image/png")  # Devuelve el resultado al que llamó


# ¿POR QUÉ ASÍ? Reutiliza pdf_ficticio de la demo: un PDF real mínimo que pasa la revisión de 'firma' del archivo.
def pdf_subido(nombre="doc.pdf"):  # Función de apoyo pdf_subido
    # Devuelve el resultado al que llamó
    return SimpleUploadedFile(nombre, pdf_ficticio("prueba").read(), content_type="application/pdf")


# ¿POR QUÉ ASÍ? get_or_create para no fallar si el tipo ya existe en la base de prueba.
def tipo(nombre="Camioneta"):  # Función de apoyo tipo
    return TipoEquipo.objects.get_or_create(nombre=nombre)[0]  # Devuelve el resultado al que llamó


# ¿POR QUÉ ASÍ? Arma el POST del formset de ítems con sus campos de control (TOTAL_FORMS, INITIAL_FORMS...): Django
# los exige y escribirlos a mano en cada prueba de OT sería largo y propenso a errores. **extra permite cambiar solo
# lo que la prueba necesita.
def datos_ot(ot, **extra):
    """Datos de POST del formulario de edición de OT con sus ítems actuales."""
    items = list(ot.items.all())  # Prepara items usando list
    # Prepara d para la prueba
    d = {"tipo": ot.tipo, "estado": ot.estado, "responsable": ot.responsable_id or "",
         "costo_estimado": "" if ot.costo_estimado is None else ot.costo_estimado,
         "fecha_inicio": ot.fecha_inicio.isoformat() if ot.fecha_inicio else "", "fecha_termino": "",
         "diagnostico": ot.diagnostico, "trabajos_realizados": ot.trabajos_realizados,
         "lectura_al_cierre": "" if ot.lectura_al_cierre is None else ot.lectura_al_cierre,
         "items-TOTAL_FORMS": len(items), "items-INITIAL_FORMS": len(items),
         "items-MIN_NUM_FORMS": 0, "items-MAX_NUM_FORMS": 1000}
    for i, it in enumerate(items):  # Recorre cada ítem con su número
        # Llama a d.update
        d.update({f"items-{i}-id": it.pk, f"items-{i}-orden": ot.pk, f"items-{i}-categoria": it.categoria,
                  f"items-{i}-descripcion": it.descripcion, f"items-{i}-proveedor": it.proveedor,
                  f"items-{i}-cantidad": it.cantidad, f"items-{i}-costo_previsto": it.costo_previsto,
                  f"items-{i}-costo_real": "" if it.costo_real is None else it.costo_real,
                  f"items-{i}-estado": it.estado})
    d.update(extra)  # Llama a d.update
    return d  # Devuelve los datos listos para el formulario


# CONCEPTO · TestCase: cada método que empieza con test_ es una prueba. Django crea una base temporal vacía,
#   corre la prueba y deshace todo al final. self.assert...() comprueba un resultado: si no se cumple, la prueba falla.
#   self.client / Client() es un navegador falso que pide páginas sin abrir un navegador real.
# ¿POR QUÉ ASÍ? Clase base con los MISMOS datos que 'python manage.py cargar_demo': las pruebas usan los mismos
# equipos y cuentas que se muestran en la presentación, así lo que se prueba es lo que se demuestra.
# override_settings(MEDIA_ROOT=carpeta temporal) para que las fotos de prueba no ensucien la carpeta media real.
@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class DatosDemo(TestCase):
    """Carga los mismos roles, cuentas y equipos ficticios de `python manage.py cargar_demo`."""

    # Prepara los datos de prueba UNA vez para todo el grupo (equipos, usuarios, contratos...).
    # ¿POR QUÉ ASÍ? setUpTestData carga los datos UNA vez por clase (no antes de cada prueba): Django los restaura
    # después de cada prueba con transacciones, lo que hace la suite mucho más rápida que recargar la demo 200 veces.
    @classmethod
    def setUpTestData(cls):
        call_command("cargar_demo", stdout=io.StringIO())  # Ejecuta el comando 'python manage.py cargar_demo'
        cls.camioneta = Activo.objects.get(codigo="CM-01")      # 9.620 km, aviso 9.500, asignada a FAENA NORTE
        cls.camioneta2 = Activo.objects.get(codigo="CM-02")     # FAENA SUR, SOAP vence en 20 días
        cls.grua = Activo.objects.get(codigo="GR-03")           # 214 h, aviso 200 h, FAENA NORTE
        cls.camion_bloqueado = Activo.objects.get(codigo="CT-07")  # revisión técnica vencida
        cls.ot_gr01 = OrdenTrabajo.objects.get(activo__codigo="GR-01")  # en ejecución, 1 ítem sin costo real
        cls.norte = Contrato.objects.get(denominacion="FAENA NORTE")  # Cambia norte para preparar el caso
        cls.sur = Contrato.objects.get(denominacion="FAENA SUR")  # Cambia sur para preparar el caso
        cls.admin = User.objects.get(username="admin")  # Cambia admin para preparar el caso

    # ¿POR QUÉ ASÍ? Al terminar se borra la carpeta temporal de archivos para no dejar basura en el disco.
    @classmethod
    def tearDownClass(cls):  # Función de apoyo tearDownClass
        super().tearDownClass()  # Limpieza normal de Django al terminar el grupo
        shutil.rmtree(MEDIA_TEMPORAL, ignore_errors=True)  # Llama a shutil.rmtree

    # Se ejecuta ANTES de cada prueba del grupo.
    # ¿POR QUÉ ASÍ? Antes de cada prueba se limpia la caché (contador de intentos de login) y la bandeja de correos
    # falsa: cada prueba parte de cero y no depende del orden en que se ejecutan.
    def setUp(self):
        cache.clear()  # Llama a cache.clear
        mail.outbox = []  # Cambia outbox para preparar el caso

    # Ayudante: inicia sesión como el usuario indicado y devuelve el 'navegador' de prueba (Client).
    # ¿POR QUÉ ASÍ? Ayudante que inicia sesión y además VERIFICA que el login funcionó: si falla, la prueba se detiene
    # aquí con un mensaje claro y no más adelante con un error confuso.
    def entrar(self, usuario):
        c = Client()  # Navegador de prueba sin sesión iniciada
        # Comprueba que sea VERDADERO: c.login(username=usuario, password=CLAVE)
        self.assertTrue(c.login(username=usuario, password=CLAVE))
        return c  # Devuelve el resultado al que llamó

    # Ayudante: crea un equipo nuevo para la prueba.
    # ¿POR QUÉ ASÍ? Crea un equipo con sus documentos aprobados y recalcula su estado, para que parta 'Disponible'
    # salvo que la prueba pida lo contrario (con_docs=False).
    def nuevo_activo(self, codigo="NV-01", tipo_nombre="Grúa horquilla", con_docs=True, **kw):
        # Prepara datos usando dict
        datos = dict(codigo=codigo, nombre="Equipo nuevo", tipo=tipo(tipo_nombre), unidad="h", intervalo=250, umbral_aviso=200)
        datos.update(kw)  # Reemplaza solo los campos que esta prueba quiere cambiar
        activo = Activo.objects.create(**datos)  # Crea un registro de Activo de prueba
        if con_docs:  # Condición del caso
            for t in activo.tipo.documentos_exigidos.all():  # Repite la comprobación para cada t
                # Crea un registro de DocumentoEquipo de prueba
                DocumentoEquipo.objects.create(activo=activo, tipo=t, archivo="documentos/x.pdf", estado="aprobado",
                                               fecha_emision=HOY() - timedelta(days=10),
                                               fecha_vencimiento=HOY() + timedelta(days=200), subido_por=self.admin)
        activo.recalcular_estado()  # Llama a activo.recalcular_estado
        return activo  # Devuelve el resultado al que llamó


# ===========================================================================
# Pruebas unitarias del modelo y de los formularios
# ===========================================================================
# ======================================================================
# GRUPO DE PRUEBAS: PruebasUnitariasModelo (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Pruebas UNITARIAS: prueban el modelo directamente, sin pasar por páginas. Son rápidas y señalan con
# precisión qué regla falló (ej. el aviso a 9.500 km exactos).
class PruebasUnitariasModelo(TestCase):
    # Ayudante: crea un equipo nuevo para la prueba.
    # ¿POR QUÉ ASÍ? Ayudante propio de esta clase porque hereda de TestCase (sin los datos de la demo).
    def nuevo_activo(self, **kw):
        # Prepara datos usando dict
        datos = dict(codigo="T-01", nombre="Camioneta", tipo=tipo(), unidad="km",
                     intervalo=10000, umbral_aviso=9500, ultima_mantencion_en=0)
        datos.update(kw)  # Reemplaza solo los campos que esta prueba quiere cambiar
        return Activo.objects.create(**datos)  # Devuelve el resultado al que llamó

    # PRUEBA: comprueba que codigo duplicado rechazado.
    def test_PR01_codigo_duplicado_rechazado(self):
        self.nuevo_activo()  # Usa el ayudante nuevo_activo de esta clase de pruebas
        # Lo de adentro DEBE fallar con IntegrityError (si no falla, la prueba falla)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.nuevo_activo()  # Usa el ayudante nuevo_activo de esta clase de pruebas

    # PRUEBA: comprueba que camioneta 9499 km no avisa.
    def test_PR04a_camioneta_9499_km_no_avisa(self):
        # Comprueba que sea FALSO: self.nuevo_activo(lectura_actual=9499).requiere_aviso
        self.assertFalse(self.nuevo_activo(lectura_actual=9499).requiere_aviso)

    # PRUEBA: comprueba que camioneta 9500 km avisa.
    def test_PR04b_camioneta_9500_km_avisa(self):
        # Comprueba que sea VERDADERO: self.nuevo_activo(lectura_actual=9500).requiere_aviso
        self.assertTrue(self.nuevo_activo(lectura_actual=9500).requiere_aviso)

    # PRUEBA: comprueba que grua 199 h no avisa y 200 h avisa.
    def test_PR04c_grua_199_h_no_avisa_y_200_h_avisa(self):
        # Usa el ayudante nuevo_activo de esta clase de pruebas
        g = self.nuevo_activo(codigo="G-01", unidad="h", intervalo=250, umbral_aviso=200, lectura_actual=199)
        # Comprueba que sea FALSO: g.requiere_aviso
        self.assertFalse(g.requiere_aviso)
        g.lectura_actual = 200  # Cambia lectura_actual para preparar el caso
        # Comprueba que sea VERDADERO: g.requiere_aviso
        self.assertTrue(g.requiere_aviso)

    # PRUEBA: comprueba que proxima mantencion desde ultima.
    def test_PR04d_proxima_mantencion_desde_ultima(self):
        # Usa el ayudante nuevo_activo de esta clase de pruebas
        g = self.nuevo_activo(codigo="G-02", unidad="h", intervalo=250, umbral_aviso=200, ultima_mantencion_en=250)
        # Comprueba que g.proxima_mantencion sea igual a 500
        self.assertEqual(g.proxima_mantencion, 500)
        # Comprueba que g.proximo_aviso sea igual a 450
        self.assertEqual(g.proximo_aviso, 450)

    # PRUEBA: comprueba que diferencia con costos completos.
    def test_PR05a_diferencia_con_costos_completos(self):
        ot = OrdenTrabajo.objects.create(activo=self.nuevo_activo())  # Crea un registro de OrdenTrabajo de prueba
        # Crea un registro de ItemOT de prueba
        ItemOT.objects.create(orden=ot, descripcion="Filtro", costo_previsto=100000, costo_real=120000)
        # Comprueba que sea VERDADERO: ot.costo_completo
        self.assertTrue(ot.costo_completo)
        # Comprueba que ot.diferencia sea igual a 20000
        self.assertEqual(ot.diferencia, 20000)

    # PRUEBA: comprueba que costo pendiente no se informa como ahorro.
    def test_PR05b_costo_pendiente_no_se_informa_como_ahorro(self):
        ot = OrdenTrabajo.objects.create(activo=self.nuevo_activo())  # Crea un registro de OrdenTrabajo de prueba
        # Crea un registro de ItemOT de prueba
        ItemOT.objects.create(orden=ot, descripcion="Filtro", costo_previsto=100000, costo_real=80000)
        # Crea un registro de ItemOT de prueba
        ItemOT.objects.create(orden=ot, descripcion="Aceite", costo_previsto=50000, costo_real=None)
        # Comprueba que sea FALSO: ot.costo_completo
        self.assertFalse(ot.costo_completo)
        # Comprueba que no haya valor (None).
        self.assertIsNone(ot.diferencia)
        # Comprueba que ot.total_real sea igual a 80000
        self.assertEqual(ot.total_real, 80000)

    # PRUEBA: comprueba que costos agregados coinciden con el calculo por ot.
    def test_PR20a_costos_agregados_coinciden_con_el_calculo_por_ot(self):
        ot = OrdenTrabajo.objects.create(activo=self.nuevo_activo())  # Crea un registro de OrdenTrabajo de prueba
        # Crea un registro de ItemOT de prueba
        ItemOT.objects.create(orden=ot, descripcion="A", costo_previsto=100, costo_real=90)
        # Crea un registro de ItemOT de prueba
        ItemOT.objects.create(orden=ot, descripcion="B", costo_previsto=50, costo_real=None)
        anotada = OrdenTrabajo.objects.con_costos().get(pk=ot.pk)  # Prepara anotada para la prueba
        # Comprueba que el valor obtenido sea igual al esperado.
        self.assertEqual((anotada.total_previsto, anotada.total_real, anotada.items_sin_costo_real), (150, 90, 1))

    # PRUEBA: comprueba que alertas calculadas en la base.
    def test_PR20b_alertas_calculadas_en_la_base(self):
        self.nuevo_activo(codigo="A-1", lectura_actual=9500)  # Usa el ayudante nuevo_activo de esta clase de pruebas
        self.nuevo_activo(codigo="A-2", lectura_actual=9499)  # Usa el ayudante nuevo_activo de esta clase de pruebas
        # Usa el ayudante nuevo_activo de esta clase de pruebas
        self.nuevo_activo(codigo="A-3", lectura_actual=19600, ultima_mantencion_en=10000)
        codigos = set(Activo.objects.con_aviso().values_list("codigo", flat=True))  # Prepara codigos usando set
        # Comprueba que codigos sea igual a {'A-1', 'A-3'}
        self.assertEqual(codigos, {"A-1", "A-3"})

    # PRUEBA: comprueba que dias detenido.
    def test_PR08a_dias_detenido(self):
        # Prepara ot usando OrdenTrabajo
        ot = OrdenTrabajo(activo=self.nuevo_activo(), fecha_inicio=date(2026, 10, 1), fecha_termino=date(2026, 10, 4))
        # Comprueba que ot.dias_detenido sea igual a 3
        self.assertEqual(ot.dias_detenido, 3)


# ======================================================================
# GRUPO DE PRUEBAS: PruebasUnitariasFormularios (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Pruebas unitarias de formularios: se llama a form.is_valid() directamente para probar cada validación
# sin necesidad de iniciar sesión ni cargar pantallas.
class PruebasUnitariasFormularios(TestCase):
    # Prepara los datos de prueba UNA vez para todo el grupo (equipos, usuarios, contratos...).
    # ¿POR QUÉ ASÍ? Datos mínimos (roles y tipos) para que los formularios tengan opciones válidas.
    @classmethod
    def setUpTestData(cls):
        # Cambia activo para preparar el caso
        cls.activo = Activo.objects.create(codigo="F-01", nombre="Camioneta", tipo=tipo(), lectura_actual=9410)

    # Ayudante: arma los datos de un formulario válido (se cambian solo los campos que interesan en cada prueba).
    # ¿POR QUÉ ASÍ? Datos válidos de base: cada prueba cambia SOLO el campo que quiere romper, así se sabe exactamente
    # qué validación se está probando.
    def datos(self, **kw):
        # Prepara d para la prueba
        d = {"activo": self.activo.pk, "valor": 9620, "condicion": "operativo", "observaciones": "", "justificacion": ""}
        d.update(kw)  # Reemplaza solo los campos que esta prueba quiere cambiar
        return d  # Devuelve los datos listos para el formulario

    # PRUEBA: comprueba que lectura mayor valida.
    def test_PR02a_lectura_mayor_valida(self):
        # Comprueba que sea VERDADERO: ReporteEntregaForm(self.datos()).is_valid()
        self.assertTrue(ReporteEntregaForm(self.datos()).is_valid())

    # PRUEBA: comprueba que lectura menor sin justificacion rechazada.
    def test_PR02b_lectura_menor_sin_justificacion_rechazada(self):
        f = ReporteEntregaForm(self.datos(valor=9300))  # Arma el formulario ReporteEntregaForm con datos de prueba
        # Comprueba que sea FALSO: f.is_valid()
        self.assertFalse(f.is_valid())
        # Comprueba que 'menor que la vigente' esté en f.errors['justificacion'][0]
        self.assertIn("menor que la vigente", f.errors["justificacion"][0])

    # PRUEBA: comprueba que lectura menor con justificacion aceptada.
    def test_PR02c_lectura_menor_con_justificacion_aceptada(self):
        # Comprueba que sea VERDADERO: ReporteEntregaForm(self.datos(valor=9300, justificacion='Cambio de odómetro')).is_valid()
        self.assertTrue(ReporteEntregaForm(self.datos(valor=9300, justificacion="Cambio de odómetro")).is_valid())

    # PRUEBA: comprueba que lectura negativa rechazada.
    def test_PR02d_lectura_negativa_rechazada(self):
        # Comprueba que sea FALSO: ReporteEntregaForm(self.datos(valor=-5)).is_valid()
        self.assertFalse(ReporteEntregaForm(self.datos(valor=-5)).is_valid())

    # PRUEBA: comprueba que falla sin descripcion rechazada.
    def test_PR02e_falla_sin_descripcion_rechazada(self):
        f = ReporteEntregaForm(self.datos(condicion="falla"))  # Arma el formulario ReporteEntregaForm con datos de prueba
        # Comprueba que sea FALSO: f.is_valid()
        self.assertFalse(f.is_valid())
        # Comprueba que 'observaciones' esté en f.errors
        self.assertIn("observaciones", f.errors)

    # PRUEBA: comprueba que revision de entrega se guarda como json.
    def test_PR02f_revision_de_entrega_se_guarda_como_json(self):
        # Arma el formulario ReporteEntregaForm con datos de prueba
        f = ReporteEntregaForm(self.datos(chk_neumaticos="observado", chk_luces="ok"))
        # Comprueba que sea VERDADERO: f.is_valid()  →  f.errors
        self.assertTrue(f.is_valid(), f.errors)
        lectura = f.save(commit=False)  # Prepara lectura para la prueba
        lectura.autor = User.objects.create_user("x", password="Clave-segura-1")  # Cambia autor para preparar el caso
        lectura.save()  # Guarda lectura en la base
        lectura.refresh_from_db()  # Vuelve a leer lectura desde la base para ver lo que quedó guardado
        # Comprueba que lectura.checklist['neumaticos'] sea igual a 'observado'
        self.assertEqual(lectura.checklist["neumaticos"], "observado")
        # Comprueba que len(lectura.checklist) sea igual a 6
        self.assertEqual(len(lectura.checklist), 6)

    # PRUEBA: comprueba que archivo que no es imagen rechazado.
    def test_PR17a_archivo_que_no_es_imagen_rechazado(self):
        # Prepara falso usando SimpleUploadedFile
        falso = SimpleUploadedFile("virus.png", b"MZ\x90\x00 no es una imagen", content_type="image/png")
        f = ReporteEntregaForm(self.datos(), {"fotos": [falso]})  # Arma el formulario ReporteEntregaForm con datos de prueba
        # Comprueba que sea FALSO: f.is_valid()
        self.assertFalse(f.is_valid())
        # Comprueba que 'fotos' esté en f.errors
        self.assertIn("fotos", f.errors)

    # PRUEBA: comprueba que imagen sobre 5 mb rechazada.
    def test_PR17b_imagen_sobre_5_mb_rechazada(self):
        grande = imagen_png()  # Prepara grande usando imagen_png
        grande.size = 6 * 1024 * 1024  # Cambia size para preparar el caso
        # Arma el formulario ReporteEntregaForm con datos de prueba
        f = ReporteEntregaForm(self.datos(), {"fotos": [grande]})
        # Comprueba que sea FALSO: f.is_valid()
        self.assertFalse(f.is_valid())
        # Comprueba que '5 MB' esté en str(f.errors['fotos'])
        self.assertIn("5 MB", str(f.errors["fotos"]))

    # PRUEBA: comprueba que fecha termino anterior rechazada.
    def test_PR08b_fecha_termino_anterior_rechazada(self):
        ot = OrdenTrabajo.objects.create(activo=self.activo)  # Crea un registro de OrdenTrabajo de prueba
        # Arma el formulario OrdenTrabajoForm con datos de prueba
        f = OrdenTrabajoForm({"tipo": "correctiva", "estado": "abierta", "fecha_inicio": "2026-10-10",
                              "fecha_termino": "2026-10-01"}, instance=ot)
        # Comprueba que sea FALSO: f.is_valid()
        self.assertFalse(f.is_valid())
        # Comprueba que 'fecha_termino' esté en f.errors
        self.assertIn("fecha_termino", f.errors)

    # PRUEBA: comprueba que estado cerrada no se elige en el formulario.
    def test_PR08c_estado_cerrada_no_se_elige_en_el_formulario(self):
        ot = OrdenTrabajo.objects.create(activo=self.activo)  # Crea un registro de OrdenTrabajo de prueba
        # Comprueba que sea FALSO: OrdenTrabajoForm({'tipo': 'correctiva', 'estado': 'cerrada'}, instance=ot).is_valid()
        self.assertFalse(OrdenTrabajoForm({"tipo": "correctiva", "estado": "cerrada"}, instance=ot).is_valid())


# ===========================================================================
# A · Cuentas y acceso
# ===========================================================================
# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ01Cuentas (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Una clase por indicador de la pauta (RQ-01...): en la presentación se puede mostrar cada requisito con
# su prueba ejecutándose. Se prueban el caso feliz y los rechazos (RUT inválido, repetido).
class PruebasRQ01Cuentas(DatosDemo):
    """Indicador 1 (RQ-01): administración crea una cuenta; se rechaza RUT inválido y RUT repetido."""

    # Ayudante: arma los datos de un formulario válido (se cambian solo los campos que interesan en cada prueba).
    # ¿POR QUÉ ASÍ? Datos válidos de una cuenta para modificar solo el campo que se prueba.
    def datos(self, **kw):
        # Prepara d para la prueba
        d = {"username": "nuevo", "first_name": "Rosa", "last_name": "Lagos", "rut": "12.345.678-5",
             "email": "rosa@siga-emse.test", "rol": "Operador", "contratos": [self.norte.pk],
             "password1": "Grua-Segura-2026", "password2": "Grua-Segura-2026"}
        d.update(kw)  # Reemplaza solo los campos que esta prueba quiere cambiar
        return d  # Devuelve los datos listos para el formulario

    # PRUEBA: comprueba que rut valida digito verificador.
    def test_rut_valida_digito_verificador(self):
        # Comprueba que normalizar_rut('12.345.678-5') sea igual a '12345678-5'
        self.assertEqual(normalizar_rut("12.345.678-5"), "12345678-5")
        # Comprueba que normalizar_rut('11.111.111-1') sea igual a '11111111-1'
        self.assertEqual(normalizar_rut("11.111.111-1"), "11111111-1")
        for malo in ["12.345.678-9", "123", "abc-1", ""]:  # Repite la comprobación para cada malo
            # Lo de adentro DEBE fallar con ValidationError (si no falla, la prueba falla)
            with self.assertRaises(ValidationError):
                normalizar_rut(malo)  # Debe lanzar error (va dentro de assertRaises)

    # PRUEBA: comprueba que administracion crea cuenta con rut correo y rol.
    def test_administracion_crea_cuenta_con_rut_correo_y_rol(self):
        # Inicia sesión como 'admin'.
        r = self.entrar("admin").post(reverse("usuario_nuevo"), self.datos(), follow=True)
        # Comprueba que la página MUESTRE "se guardó correctamente".
        self.assertContains(r, "se guardó correctamente")
        u = User.objects.get(username="nuevo")  # Pide la página (GET) con el navegador de prueba
        # Comprueba que (u.perfil.rut, u.email, rol_de(u)) sea igual a ('12345678-5', 'rosa@siga-emse.test', 'Operador')
        self.assertEqual((u.perfil.rut, u.email, rol_de(u)), ("12345678-5", "rosa@siga-emse.test", "Operador"))
        # Comprueba que list(u.perfil.contratos.all()) sea igual a [self.norte]
        self.assertEqual(list(u.perfil.contratos.all()), [self.norte])

    # PRUEBA: comprueba que rut con digito verificador invalido se rechaza.
    def test_rut_con_digito_verificador_invalido_se_rechaza(self):
        # Inicia sesión como 'admin'.
        r = self.entrar("admin").post(reverse("usuario_nuevo"), self.datos(rut="12.345.678-9"))
        # Comprueba que la página MUESTRE "dígito verificador no corresponde".
        self.assertContains(r, "dígito verificador no corresponde")
        # Comprueba que la página MUESTRE 'value="Rosa"'.
        self.assertContains(r, 'value="Rosa"')  # no se borra lo escrito
        # Comprueba que el registro NO se haya guardado en la base de datos.
        self.assertFalse(User.objects.filter(username="nuevo").exists())

    # PRUEBA: comprueba que rut repetido se rechaza.
    def test_rut_repetido_se_rechaza(self):
        # Inicia sesión como 'admin'.
        r = self.entrar("admin").post(reverse("usuario_nuevo"), self.datos(rut="11.111.111-1"))  # RUT de «operador»
        # Comprueba que la página MUESTRE "ya está registrado en otra cuenta".
        self.assertContains(r, "ya está registrado en otra cuenta")
        # Comprueba que el registro NO se haya guardado en la base de datos.
        self.assertFalse(User.objects.filter(username="nuevo").exists())

    # PRUEBA: comprueba que solo administracion crea cuentas.
    def test_solo_administracion_crea_cuentas(self):
        for usuario in ["operador", "mantencion", "bodega", "hseq"]:  # Repite la comprobación para cada usuario
            # Comprueba que self.entrar(usuario).get(reverse('usuario_nuevo')).status_code sea igual a 403
            self.assertEqual(self.entrar(usuario).get(reverse("usuario_nuevo")).status_code, 403, usuario)


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ02Acceso (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se prueba el flujo completo de acceso con el navegador de prueba (Client): ingreso, salida, y que el
# enlace de recuperación sirva UNA vez y venza.
class PruebasRQ02Acceso(DatosDemo):
    """Indicador 2 (RQ-02): ingreso, cierre de sesión y recuperación con enlace de un solo uso que vence."""

    # PRUEBA: comprueba que login valido lleva al panel.
    def test_PR14a_login_valido_lleva_al_panel(self):
        # Navegador de prueba sin sesión iniciada
        r = Client().post(reverse("login"), {"username": "operador", "password": CLAVE})
        # Comprueba que redirija a la página indicada.
        self.assertRedirects(r, reverse("panel"))

    # PRUEBA: comprueba que login invalido muestra error generico.
    def test_PR14b_login_invalido_muestra_error_generico(self):
        # Navegador de prueba sin sesión iniciada
        r = Client().post(reverse("login"), {"username": "operador", "password": "mala"})
        # Comprueba que la página MUESTRE "Usuario o contraseña incorrectos.".
        self.assertContains(r, "Usuario o contraseña incorrectos.")

    # PRUEBA: comprueba que cerrar sesion.
    def test_PR14e_cerrar_sesion(self):
        # Inicia sesión como 'operador'.
        c = self.entrar("operador")
        c.post(reverse("logout"))  # Envía (POST) el formulario de la página 'logout'
        # Comprueba que c.get(reverse('panel')).status_code sea igual a 302
        self.assertEqual(c.get(reverse("panel")).status_code, 302)

    # ¿POR QUÉ ASÍ? Saca el enlace de recuperación del correo enviado (mail.outbox): prueba lo mismo que recibiría el
    # usuario real, en vez de fabricar el token por fuera.
    def enlace_recuperacion(self):  # Ayudante enlace_recuperacion: prepara datos o pasos que se repiten
        mail.outbox = []  # Cambia outbox para preparar el caso
        # Pide recuperar la contraseña de esa cuenta
        Client().post(reverse("recuperar"), {"email": "operador@siga-emse.test"})
        # Comprueba que len(mail.outbox) sea igual a 1
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]  # Prepara correo para la prueba
        # Comprueba que correo.attachments sea igual a []
        self.assertEqual(correo.attachments, [])
        # Devuelve el resultado al que llamó
        return re.search(r"https?://[^/]+(/recuperar/[^/\s]+/[^/\s]+/)", correo.body).group(1)

    # PRUEBA: comprueba que recuperacion con enlace de un solo uso.
    def test_recuperacion_con_enlace_de_un_solo_uso(self):
        enlace = self.enlace_recuperacion()  # Usa el ayudante enlace_recuperacion de esta clase de pruebas
        c = Client()  # Navegador de prueba sin sesión iniciada
        r = c.get(enlace, follow=True)  # Pide la página (GET) con el navegador de prueba
        # Comprueba que la página MUESTRE "Cree su nueva contraseña".
        self.assertContains(r, "Cree su nueva contraseña")
        # Pide la página (POST) con el navegador de prueba
        r = c.post(r.redirect_chain[-1][0], {"new_password1": "Pluma-Nueva-2026", "new_password2": "Pluma-Nueva-2026"}, follow=True)
        # Comprueba que la página MUESTRE "Contraseña actualizada".
        self.assertContains(r, "Contraseña actualizada")
        # Comprueba que sea VERDADERO: Client().login(username='operador', password='Pluma-Nueva-2026')
        self.assertTrue(Client().login(username="operador", password="Pluma-Nueva-2026"))
        # Segundo uso del mismo enlace: ya no sirve
        # Comprueba que la página muestre el texto esperado.
        self.assertContains(Client().get(enlace, follow=True), "ya no es válido")

    # PRUEBA: comprueba que enlace de recuperacion vence.
    def test_enlace_de_recuperacion_vence(self):
        enlace = self.enlace_recuperacion()  # Usa el ayudante enlace_recuperacion de esta clase de pruebas
        # Prepara mas_tarde para la prueba
        mas_tarde = datetime.now() + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 60)
        # Bloque con contexto (se deshace o cierra al salir)
        with mock.patch.object(default_token_generator, "_now", return_value=mas_tarde):
            # Comprueba que la página muestre el texto esperado.
            self.assertContains(Client().get(enlace, follow=True), "ya no es válido")

    # PRUEBA: comprueba que correo desconocido no revela nada.
    def test_correo_desconocido_no_revela_nada(self):
        # Navegador de prueba sin sesión iniciada
        r = Client().post(reverse("recuperar"), {"email": "nadie@ejemplo.test"}, follow=True)
        # Comprueba que la página MUESTRE "Si el correo corresponde a una cuenta activa".
        self.assertContains(r, "Si el correo corresponde a una cuenta activa")
        # Comprueba que len(mail.outbox) sea igual a 0
        self.assertEqual(len(mail.outbox), 0)


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ03Roles (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se entra con cada rol y se revisa el menú y los datos que ve, y que una cuenta desactivada no ingrese.
class PruebasRQ03Roles(DatosDemo):
    """Indicador 3 (RQ-03): cada rol ve su menú y sus datos; sin registro público; cuenta desactivada no ingresa."""

    # PRUEBA: comprueba que cada rol tiene su panel.
    def test_PR22a_cada_rol_tiene_su_panel(self):
        # Prepara esperado para la prueba
        esperado = {
            "operador": "core/panel_operador.html", "mantencion": "core/panel_mantenimiento.html",
            "bodega": "core/panel_bodega.html", "hseq": "core/panel_hseq.html", "admin": "core/panel_administrador.html",
        }
        for usuario, plantilla in esperado.items():  # Revisa cada usuario con la plantilla de panel que le corresponde
            r = self.entrar(usuario).get(reverse("panel"))  # Usa el ayudante entrar de esta clase de pruebas
            # Comprueba que se haya mostrado esa pantalla (HTML).
            self.assertTemplateUsed(r, plantilla, usuario)
            for otra in set(esperado.values()) - {plantilla}:  # Repite la comprobación para cada otra
                # Comprueba que NO se haya mostrado esa pantalla.
                self.assertTemplateNotUsed(r, otra)

    # PRUEBA: comprueba que rol se deduce del grupo.
    def test_PR22b_rol_se_deduce_del_grupo(self):
        # Prepara roles para la prueba
        roles = {u: rol_de(User.objects.get(username=u)) for u in ["operador", "mantencion", "bodega", "hseq", "admin"]}
        # Comprueba que el valor obtenido sea igual al esperado.
        self.assertEqual(roles, {"operador": "Operador", "mantencion": "Mantenimiento", "bodega": "Bodega",
                                 "hseq": "HSEQ", "admin": "Administrador"})

    # PRUEBA: comprueba que menu distinto por rol.
    def test_menu_distinto_por_rol(self):
        # Prepara menu para la prueba
        menu = {u: self.entrar(u).get(reverse("panel")).content.decode() for u in ["operador", "mantencion", "bodega", "hseq", "admin"]}
        # Comprueba que 'Nuevo reporte de entrega' esté en menu['operador']
        self.assertIn("Nuevo reporte de entrega", menu["operador"])
        # Comprueba que 'Órdenes de trabajo</a>' NO esté en menu['operador']
        self.assertNotIn("Órdenes de trabajo</a>", menu["operador"])
        # Comprueba que 'OT esperando repuesto</a>' esté en menu['bodega']
        self.assertIn("OT esperando repuesto</a>", menu["bodega"])
        # Comprueba que 'Reporte de entrega</a>' NO esté en menu['bodega']
        self.assertNotIn("Reporte de entrega</a>", menu["bodega"])
        # Comprueba que 'Documentos por revisar' esté en menu['hseq']
        self.assertIn("Documentos por revisar", menu["hseq"])
        # Comprueba que 'Órdenes de trabajo</a>' NO esté en menu['hseq']
        self.assertNotIn("Órdenes de trabajo</a>", menu["hseq"])
        for u in ["operador", "mantencion", "bodega", "hseq"]:  # Repite la comprobación para cada u
            # Comprueba que 'Usuarios y roles' NO esté en menu[u]
            self.assertNotIn("Usuarios y roles", menu[u], u)
        # Comprueba que 'Usuarios y roles' esté en menu['admin']
        self.assertIn("Usuarios y roles", menu["admin"])

    # PRUEBA: comprueba que hseq no ve costos ni ordenes.
    def test_hseq_no_ve_costos_ni_ordenes(self):
        # Inicia sesión como 'hseq'.
        c = self.entrar("hseq")
        # Comprueba que c.get(reverse('lista_ordenes')).status_code sea igual a 403
        self.assertEqual(c.get(reverse("lista_ordenes")).status_code, 403)
        r = c.get(reverse("hoja_vida", args=[self.ot_gr01.activo.pk]), {"tab": "costos"})  # Abre (GET) la página 'hoja_vida'
        # Comprueba que la página NO muestre "T5 Costo variable".
        self.assertNotContains(r, "T5 Costo variable")

    # PRUEBA: comprueba que no existe registro publico.
    def test_no_existe_registro_publico(self):
        # Repite la comprobación para cada ruta
        for ruta in ["/registro/", "/registrarse/", "/signup/", "/accounts/signup/"]:
            # Comprueba que Client().get(ruta).status_code sea igual a 302 if ruta == '/' else 404
            self.assertEqual(Client().get(ruta).status_code, 302 if ruta == "/" else 404, ruta)
        # Comprueba que la página NO muestre "Crear cuenta".
        self.assertNotContains(Client().get(reverse("login")), "Crear cuenta")

    # PRUEBA: comprueba que cuenta desactivada no ingresa y conserva historial.
    def test_PR15_cuenta_desactivada_no_ingresa_y_conserva_historial(self):
        lecturas_antes = Lectura.objects.filter(autor__username="operador").count()  # Consulta registros de Lectura
        # Inicia sesión como 'admin'.
        r = self.entrar("admin").post(reverse("usuario_activar", args=[User.objects.get(username="operador").pk]), follow=True)
        # Comprueba que la página MUESTRE "quedó desactivada".
        self.assertContains(r, "quedó desactivada")
        # Comprueba que sea FALSO: Client().login(username='operador', password=CLAVE)
        self.assertFalse(Client().login(username="operador", password=CLAVE))
        # Comprueba que Lectura.objects.filter(autor__username='operador').count() sea igual a lecturas_antes
        self.assertEqual(Lectura.objects.filter(autor__username="operador").count(), lecturas_antes)


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ04OperadorContratos (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se prueba la regla central de confidencialidad: el operador solo ve y reporta equipos de sus
# contratos, incluso si escribe a mano la dirección de otro equipo.
class PruebasRQ04OperadorContratos(DatosDemo):
    """Indicador 4 (RQ-04): un operador solo ve y reporta los equipos asignados a sus contratos."""

    # PRUEBA: comprueba que operador solo ve equipos de sus contratos.
    def test_operador_solo_ve_equipos_de_sus_contratos(self):
        # Inicia sesión como 'operador'.
        codigos = {a.codigo for a in self.entrar("operador").get(reverse("lista_activos")).context["activos"]}
        # Comprueba que codigos sea igual a {'CM-01', 'GR-01', 'GR-03'}
        self.assertEqual(codigos, {"CM-01", "GR-01", "GR-03"})       # asignados hoy a FAENA NORTE

    # PRUEBA: comprueba que no puede reportar ni abrir equipo de otro contrato.
    def test_no_puede_reportar_ni_abrir_equipo_de_otro_contrato(self):
        # Inicia sesión como 'operador'.
        c = self.entrar("operador")
        # Comprueba que c.get(reverse('hoja_vida', args=[self.camioneta2.pk])).status_code sea igual a 404
        self.assertEqual(c.get(reverse("hoja_vida", args=[self.camioneta2.pk])).status_code, 404)
        # Envía (POST) el formulario de la página 'reporte_entrega'
        r = c.post(reverse("reporte_entrega"), {"activo": self.camioneta2.pk, "valor": 25000, "condicion": "operativo",
                                                "uuid_envio": str(uuid.uuid4())})
        # Comprueba que 'activo' esté en r.context['form'].errors
        self.assertIn("activo", r.context["form"].errors)
        # Comprueba que el registro NO se haya guardado en la base de datos.
        self.assertFalse(Lectura.objects.filter(activo=self.camioneta2).exists())

    # PRUEBA: comprueba que operador con dos contratos ve ambos.
    def test_operador_con_dos_contratos_ve_ambos(self):
        # Pide la página (GET) con el navegador de prueba
        User.objects.get(username="operador").perfil.contratos.add(self.sur)
        # Inicia sesión como 'operador'.
        codigos = {a.codigo for a in self.entrar("operador").get(reverse("lista_activos")).context["activos"]}
        # Comprueba que 'CM-02' esté en codigos
        self.assertIn("CM-02", codigos)

    # PRUEBA: comprueba que operador sin contratos no ve equipos.
    def test_operador_sin_contratos_no_ve_equipos(self):
        User.objects.get(username="operador").perfil.contratos.clear()  # Pide la página (GET) con el navegador de prueba
        # Comprueba que el valor obtenido sea igual al esperado.
        self.assertEqual(self.entrar("operador").get(reverse("lista_activos")).context["activos"].paginator.count, 0)

    # PRUEBA: comprueba que al terminar la asignacion deja de verlo.
    def test_al_terminar_la_asignacion_deja_de_verlo(self):
        # Cambia datos de Asignacion directo en la base para preparar el caso
        Asignacion.objects.filter(activo=self.camioneta).update(hasta=HOY() - timedelta(days=1))
        # Inicia sesión como 'operador'.
        codigos = {a.codigo for a in self.entrar("operador").get(reverse("lista_activos")).context["activos"]}
        # Comprueba que 'CM-01' NO esté en codigos
        self.assertNotIn("CM-01", codigos)


# ===========================================================================
# B · Equipos, contratos y hoja de vida
# ===========================================================================
# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ05y06Equipos (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Hereda de TestCase (no de DatosDemo) porque necesita una base casi vacía para probar el registro de
# equipos desde cero.
@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class PruebasRQ05y06Equipos(TestCase):
    """Indicadores 5 y 6 (RQ-05, RQ-06): registro de equipo con unidad de uso; código repetido rechazado;
    pauta preventiva por equipo en km u horas."""

    # Prepara los datos de prueba UNA vez para todo el grupo (equipos, usuarios, contratos...).
    # ¿POR QUÉ ASÍ? Solo roles y tipos: lo mínimo para registrar un equipo.
    @classmethod
    def setUpTestData(cls):
        crear_tipos()  # Crea los tipos de equipo y documento
        cls.tipo = TipoEquipo.objects.get(nombre="Grúa")  # Cambia tipo para preparar el caso

    # Ayudante: arma los datos de un formulario válido (se cambian solo los campos que interesan en cada prueba).
    # ¿POR QUÉ ASÍ? Datos válidos de un equipo; cada prueba cambia solo lo que quiere probar.
    def datos(self, **kw):
        # Prepara d para la prueba
        # v2.3: marca y modelo deben venir del catálogo (catalogo_vehiculos.py).
        d = {"codigo": "zz-99", "nombre": "Grúa", "tipo": self.tipo.pk, "marca": "Toyota", "modelo": "8FG25", "anio": 2020,
             "unidad": "h", "intervalo": 250, "umbral_aviso": 200, "ultima_mantencion_en": 0, "lectura_actual": 0,
             "estado": "disponible"}
        d.update(kw)  # Reemplaza solo los campos que esta prueba quiere cambiar
        return d  # Devuelve los datos listos para el formulario

    # PRUEBA: comprueba que registra equipo con unidad y pauta.
    def test_registra_equipo_con_unidad_y_pauta(self):
        f = ActivoAdminForm(self.datos(), {"foto": imagen_png()})  # Arma el formulario ActivoAdminForm con datos de prueba
        # Comprueba que sea VERDADERO: f.is_valid()  →  f.errors
        self.assertTrue(f.is_valid(), f.errors)
        a = f.save()  # Prepara a para la prueba
        # Comprueba que (a.codigo, a.unidad, a.intervalo, a.umbral_aviso) sea igual a ('ZZ-99', 'h', 250, 200)
        self.assertEqual((a.codigo, a.unidad, a.intervalo, a.umbral_aviso), ("ZZ-99", "h", 250, 200))

    # PRUEBA: comprueba que codigo repetido se rechaza sin importar mayusculas.
    def test_codigo_repetido_se_rechaza_sin_importar_mayusculas(self):
        Activo.objects.create(codigo="ZZ-99", nombre="Grúa", tipo=self.tipo)  # Crea un registro de Activo de prueba
        # Arma el formulario ActivoAdminForm con datos de prueba
        f = ActivoAdminForm(self.datos(codigo="zz-99"), {"foto": imagen_png()})
        # Comprueba que sea FALSO: f.is_valid()
        self.assertFalse(f.is_valid())
        # Comprueba que 'Ya existe un equipo' esté en str(f.errors['codigo'])
        self.assertIn("Ya existe un equipo", str(f.errors["codigo"]))

    # PRUEBA: comprueba que datos obligatorios.
    def test_datos_obligatorios(self):
        f = ActivoAdminForm(self.datos(marca="", anio=""), {})  # Arma el formulario ActivoAdminForm con datos de prueba
        # Comprueba que sea FALSO: f.is_valid()
        self.assertFalse(f.is_valid())
        for campo in ["marca", "anio", "foto"]:  # Repite la comprobación para cada campo
            # Comprueba que campo esté en f.errors
            self.assertIn(campo, f.errors)

    # PRUEBA: comprueba que pauta en km y en horas.
    def test_pauta_en_km_y_en_horas(self):
        # Arma el formulario ActivoAdminForm con datos de prueba
        km = ActivoAdminForm(self.datos(codigo="KM-1", unidad="km", intervalo=10000, umbral_aviso=9500), {"foto": imagen_png()})
        # Comprueba que sea VERDADERO: km.is_valid()  →  km.errors
        self.assertTrue(km.is_valid(), km.errors)
        # Comprueba que km.save().proximo_aviso sea igual a 9500
        self.assertEqual(km.save().proximo_aviso, 9500)

    # PRUEBA: comprueba que aviso no puede superar el intervalo.
    def test_aviso_no_puede_superar_el_intervalo(self):
        # Arma el formulario ActivoAdminForm con datos de prueba
        f = ActivoAdminForm(self.datos(umbral_aviso=300), {"foto": imagen_png()})
        # Comprueba que sea FALSO: f.is_valid()
        self.assertFalse(f.is_valid())
        # Comprueba que 'umbral_aviso' esté en f.errors
        self.assertIn("umbral_aviso", f.errors)

    # PRUEBA: comprueba que administracion registra equipo desde la aplicacion.
    def test_administracion_registra_equipo_desde_la_aplicacion(self):
        """Se registra desde «Configuración › Registrar equipo», sin pasar por el administrador de Django."""
        call_command("cargar_demo", stdout=io.StringIO())  # Ejecuta el comando 'python manage.py cargar_demo'
        c = Client()  # Navegador de prueba sin sesión iniciada
        c.login(username="admin", password=CLAVE)  # Llama a c.login
        # Comprueba que c.get(reverse('activo_nuevo')).status_code sea igual a 200
        self.assertEqual(c.get(reverse("activo_nuevo")).status_code, 200)
        datos = self.datos(codigo="NUEVO-1")  # Usa el ayudante datos de esta clase de pruebas
        datos["foto"] = imagen_png()  # Agrega una foto válida
        r = c.post(reverse("activo_nuevo"), datos, follow=True)  # Envía (POST) el formulario de la página 'activo_nuevo'
        # Comprueba que el servidor responda 200 (la página abrió bien).
        self.assertEqual(r.status_code, 200)
        nuevo = Activo.objects.get(codigo="NUEVO-1")  # Pide la página (GET) con el navegador de prueba
        # Comprueba que el registro SÍ exista en la base de datos.
        self.assertTrue(RegistroAuditoria.objects.filter(operacion="Registrar equipo", usuario__username="admin").exists())
        # Envía (POST) el formulario de la página 'activo_nuevo'
        r = c.post(reverse("activo_nuevo"), {**self.datos(codigo="nuevo-1"), "foto": imagen_png()})
        # Comprueba que la página MUESTRE "Ya existe un equipo".
        self.assertContains(r, "Ya existe un equipo")
        # Al editar no hay que volver a subir la foto, y el código sigue siendo único
        r = c.post(reverse("activo_editar", args=[nuevo.pk]), self.datos(codigo="NUEVO-1", marca="Hyster", modelo="H50FT"))
        # Comprueba que el servidor responda 302 (redirigió a otra página).
        self.assertEqual(r.status_code, 302)
        nuevo.refresh_from_db()  # Vuelve a leer nuevo desde la base para ver lo que quedó guardado
        # Comprueba que nuevo.marca sea igual a 'Hyster' (v2.3: marca del catálogo)
        self.assertEqual(nuevo.marca, "Hyster")
        # Comprueba que sea VERDADERO: nuevo.foto
        self.assertTrue(nuevo.foto)

    # PRUEBA: comprueba que solo administracion registra equipos.
    def test_solo_administracion_registra_equipos(self):
        call_command("cargar_demo", stdout=io.StringIO())  # Ejecuta el comando 'python manage.py cargar_demo'
        c = Client()  # Navegador de prueba sin sesión iniciada
        c.login(username="mantencion", password=CLAVE)  # Llama a c.login
        # Comprueba que c.get(reverse('activo_nuevo')).status_code sea igual a 403
        self.assertEqual(c.get(reverse("activo_nuevo")).status_code, 403)


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ07HojaDeVida (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se revisa que la hoja de vida muestre lecturas, fotos, OT, fallas y costos, y que los filtros por
# fecha y tipo funcionen.
class PruebasRQ07HojaDeVida(DatosDemo):
    """Indicador 7 (RQ-07): hoja de vida con lecturas y fotos, OT, fallas y costos; filtra por fecha y tipo."""

    # PRUEBA: comprueba que filtra ot por tipo.
    def test_PR13b_filtra_ot_por_tipo(self):
        # Inicia sesión como 'mantencion'.
        c = self.entrar("mantencion")
        url = reverse("hoja_vida", args=[self.grua.pk])  # Prepara url usando reverse
        # Comprueba que la página MUESTRE "Mantención 250 h".
        self.assertContains(c.get(url), "Mantención 250 h")
        r = c.get(url, {"tipo": "correctiva"})  # Pide la página (GET) con el navegador de prueba
        # Comprueba que la página MUESTRE "Cambio de bomba".
        self.assertContains(r, "Cambio de bomba")
        # Comprueba que la página NO muestre "Mantención 250 h".
        self.assertNotContains(r, "Mantención 250 h")

    # PRUEBA: comprueba que filtra por fecha.
    def test_filtra_por_fecha(self):
        # Inicia sesión como 'mantencion'.
        c = self.entrar("mantencion")
        url = reverse("hoja_vida", args=[self.grua.pk])  # Prepara url usando reverse
        # Pide la página (GET) con el navegador de prueba
        r = c.get(url, {"desde": (HOY() - timedelta(days=60)).isoformat()})
        # Comprueba que la página MUESTRE "Mantención 250 h".
        self.assertContains(r, "Mantención 250 h")      # hace 45 días
        # Comprueba que la página NO muestre "Cambio de bomba".
        self.assertNotContains(r, "Cambio de bomba")    # hace 130 días

    # PRUEBA: comprueba que lecturas con fotos fallas y costos.
    def test_lecturas_con_fotos_fallas_y_costos(self):
        # Como 'operador', envía el formulario de la página 'reporte_entrega'
        self.entrar("operador").post(reverse("reporte_entrega"), {
            "activo": self.camioneta.pk, "valor": 9800, "condicion": "falla", "observaciones": "Rayón y fuga",
            "fotos": [imagen_png("puerta.png")], "uuid_envio": str(uuid.uuid4())})
        # Inicia sesión como 'mantencion'.
        c = self.entrar("mantencion")
        url = reverse("hoja_vida", args=[self.camioneta.pk])  # Prepara url usando reverse
        r = c.get(url, {"tab": "lecturas"})  # Pide la página (GET) con el navegador de prueba
        # Comprueba que la página MUESTRE "/archivos/".
        self.assertContains(r, "/archivos/")            # foto con enlace temporal
        # Comprueba que la página MUESTRE "Rayón y fuga".
        self.assertContains(r, "Rayón y fuga")
        r = c.get(url, {"tab": "lecturas", "tipo": "operativo"})  # Pide la página (GET) con el navegador de prueba
        # Comprueba que la página NO muestre "Rayón y fuga".
        self.assertNotContains(r, "Rayón y fuga")
        # Comprueba que la página muestre el texto esperado.
        self.assertContains(c.get(url, {"tab": "fallas"}), "Rayón y fuga")
        # Comprueba que la página muestre el texto esperado.
        self.assertContains(c.get(url, {"tab": "costos"}), "T5 Costo variable")
        # Comprueba que la página MUESTRE "Cambio de neumático".
        self.assertContains(c.get(url), "Cambio de neumático")

    # PRUEBA: comprueba que hoja de vida advierte costo incompleto.
    def test_PR05d_hoja_de_vida_advierte_costo_incompleto(self):
        # Inicia sesión como 'mantencion'.
        r = self.entrar("mantencion").get(reverse("hoja_vida", args=[self.ot_gr01.activo.pk]), {"tab": "costos"})
        # Comprueba que la página MUESTRE "Incompleto".
        self.assertContains(r, "Incompleto")


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ08Configuracion (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se prueba que la configuración (contratos, tipos) se hace desde la aplicación, sin tocar el código, y
# que desactivar no borra el historial.
class PruebasRQ08Configuracion(DatosDemo):
    """Indicador 8 (RQ-08): crear y desactivar contratos, tipos de equipo y de documento sin tocar el código."""

    # PRUEBA: comprueba que crea y desactiva contrato desde administracion.
    def test_crea_y_desactiva_contrato_desde_administracion(self):
        # Inicia sesión como 'admin'.
        c = self.entrar("admin")
        # Envía (POST) el formulario de la página 'catalogo'
        r = c.post(reverse("catalogo", args=["contratos"]), {"numero": "ct-9", "denominacion": "PUERTO"}, follow=True)
        # Comprueba que la página MUESTRE "se guardó correctamente".
        self.assertContains(r, "se guardó correctamente")
        nuevo = Contrato.objects.get(numero="CT-9")  # Pide la página (GET) con el navegador de prueba
        # Comprueba que sea VERDADERO: nuevo.activo
        self.assertTrue(nuevo.activo)
        # Envía (POST) el formulario de la página 'catalogo_activar'
        c.post(reverse("catalogo_activar", args=["contratos", nuevo.pk]))
        nuevo.refresh_from_db()  # Vuelve a leer nuevo desde la base para ver lo que quedó guardado
        # Comprueba que sea FALSO: nuevo.activo
        self.assertFalse(nuevo.activo)
        # Un contrato desactivado no recibe asignaciones
        with self.assertRaises(ValidationError):
            # Ejecuta la regla de negocio servicios.crear_asignacion
            servicios.crear_asignacion(self.grua, nuevo, HOY() + timedelta(days=70), HOY() + timedelta(days=80), self.admin)
        r = c.get(reverse("asignaciones"))  # Abre (GET) la página 'asignaciones'
        # Comprueba que nuevo NO esté en r.context['form'].fields['contrato'].queryset
        self.assertNotIn(nuevo, r.context["form"].fields["contrato"].queryset)
        # Número repetido (sin importar mayúsculas) se rechaza junto al campo
        r = c.post(reverse("catalogo", args=["contratos"]), {"numero": "ct-9", "denominacion": "OTRO"})
        # Comprueba que la página MUESTRE "Ya existe un contrato con ese número".
        self.assertContains(r, "Ya existe un contrato con ese número")

    # PRUEBA: comprueba que edita contrato.
    def test_edita_contrato(self):
        # Inicia sesión como 'admin'.
        c = self.entrar("admin")
        # Envía (POST) el formulario de la página 'catalogo_editar'
        c.post(reverse("catalogo_editar", args=["contratos", self.norte.pk]), {"numero": self.norte.numero, "denominacion": "FAENA NORTE 2"})
        self.norte.refresh_from_db()  # Vuelve a leer self.norte desde la base para ver lo que quedó guardado
        # Comprueba que self.norte.denominacion sea igual a 'FAENA NORTE 2'
        self.assertEqual(self.norte.denominacion, "FAENA NORTE 2")
        # Comprueba que el registro SÍ exista en la base de datos.
        self.assertTrue(RegistroAuditoria.objects.filter(operacion="Editar contrato").exists())

    # PRUEBA: comprueba que tipo de equipo y documentos exigidos configurables.
    def test_tipo_de_equipo_y_documentos_exigidos_configurables(self):
        # Inicia sesión como 'admin'.
        c = self.entrar("admin")
        # Envía (POST) el formulario de la página 'catalogo'
        c.post(reverse("catalogo", args=["tipos-documento"]), {"nombre": "Seguro de carga"})
        doc = TipoDocumento.objects.get(nombre="Seguro de carga")  # Pide la página (GET) con el navegador de prueba
        # Envía (POST) el formulario de la página 'catalogo'
        c.post(reverse("catalogo", args=["tipos-equipo"]), {"nombre": "Retroexcavadora", "documentos_exigidos": [doc.pk]})
        t = TipoEquipo.objects.get(nombre="Retroexcavadora")  # Pide la página (GET) con el navegador de prueba
        # Comprueba que list(t.documentos_exigidos.all()) sea igual a [doc]
        self.assertEqual(list(t.documentos_exigidos.all()), [doc])
        # Envía (POST) el formulario de la página 'catalogo_activar'
        c.post(reverse("catalogo_activar", args=["tipos-documento", doc.pk]))
        # Envía (POST) el formulario de la página 'catalogo_activar'
        c.post(reverse("catalogo_activar", args=["tipos-equipo", t.pk]))
        # Comprueba que sea FALSO: TipoDocumento.objects.get(pk=doc.pk).activo
        self.assertFalse(TipoDocumento.objects.get(pk=doc.pk).activo)
        # Comprueba que sea FALSO: TipoEquipo.objects.get(pk=t.pk).activo
        self.assertFalse(TipoEquipo.objects.get(pk=t.pk).activo)
        # Un tipo de documento desactivado deja de exigirse
        a = self.nuevo_activo(codigo="RX-1", tipo_nombre="Retroexcavadora", con_docs=False)
        # Comprueba que a.documentos_faltantes() sea igual a []
        self.assertEqual(a.documentos_faltantes(), [])
        # Los desactivados siguen a la vista con el filtro «Solo desactivados»
        # Comprueba que la página muestre el texto esperado.
        self.assertContains(c.get(reverse("catalogo", args=["tipos-equipo"]), {"ver": "inactivos"}), "Retroexcavadora")

    # PRUEBA: comprueba que solo administracion configura.
    def test_solo_administracion_configura(self):
        for usuario in ["operador", "mantencion", "bodega", "hseq"]:  # Repite la comprobación para cada usuario
            c = self.entrar(usuario)  # Usa el ayudante entrar de esta clase de pruebas
            for clave in ["contratos", "tipos-equipo", "tipos-documento"]:  # Repite la comprobación para cada clave
                # Comprueba que c.get(reverse('catalogo', args=[clave])).status_code sea igual a 403
                self.assertEqual(c.get(reverse("catalogo", args=[clave])).status_code, 403, (usuario, clave))
            # Comprueba que c.post(reverse('catalogo_activar', args=['contratos', self.norte.pk])).status_code sea igual a 403
            self.assertEqual(c.post(reverse("catalogo_activar", args=["contratos", self.norte.pk])).status_code, 403)
            # Comprueba que c.get(reverse('auditoria')).status_code sea igual a 403
            self.assertEqual(c.get(reverse("auditoria")).status_code, 403, usuario)
        # Comprueba que self.entrar('admin').get(reverse('catalogo', args=['no-existe'])).status_code sea igual a 404
        self.assertEqual(self.entrar("admin").get(reverse("catalogo", args=["no-existe"])).status_code, 404)

    # PRUEBA: comprueba que no se borran contratos para conservar historial.
    def test_no_se_borran_contratos_para_conservar_historial(self):
        # Inicia sesión como 'admin'.
        r = self.entrar("admin").get(reverse("admin:core_contrato_delete", args=[self.norte.pk]))
        # Comprueba que el servidor responda 403 (acceso denegado).
        self.assertEqual(r.status_code, 403)


# ======================================================================
# GRUPO DE PRUEBAS: PruebasIngresoSinAdministradorDjango (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Comprueba que el personal nunca necesita el admin técnico de Django y que /admin/ usa el login de SIGA
# (una sola puerta de entrada).
class PruebasIngresoSinAdministradorDjango(DatosDemo):
    """El personal ingresa y configura todo desde SIGA EMSE; nunca ve la pantalla del administrador de Django."""

    # PRUEBA: comprueba que ingreso del administrador de django usa el login de siga.
    def test_ingreso_del_administrador_de_django_usa_el_login_de_siga(self):
        r = Client().get(reverse("admin:login"))  # Navegador de prueba sin sesión iniciada
        # Comprueba que el servidor responda 302 (redirigió a otra página).
        self.assertEqual(r.status_code, 302)
        # Comprueba que sea VERDADERO: r['Location'].startswith(reverse('login'))
        self.assertTrue(r["Location"].startswith(reverse("login")))
        r = Client().get("/admin/", follow=True)  # Navegador de prueba sin sesión iniciada
        # Comprueba que se haya mostrado esa pantalla (HTML).
        self.assertTemplateUsed(r, "registration/login.html")

    # PRUEBA: comprueba que cuenta sin acceso tecnico recibe 403 y no otro login.
    def test_cuenta_sin_acceso_tecnico_recibe_403_y_no_otro_login(self):
        # Inicia sesión como 'operador'.
        r = self.entrar("operador").get("/admin/", follow=True)
        # Comprueba que el servidor responda 403 (acceso denegado).
        self.assertEqual(r.status_code, 403)
        # Comprueba que NO se haya mostrado esa pantalla.
        self.assertTemplateNotUsed(r, "admin/login.html")

    # PRUEBA: comprueba que redireccion externa no permitida.
    def test_redireccion_externa_no_permitida(self):
        # Inicia sesión como 'admin'.
        r = self.entrar("admin").get(reverse("admin:login"), {"next": "https://sitio-malicioso.test/"})
        # Comprueba que r['Location'] sea igual a reverse('admin:index')
        self.assertEqual(r["Location"], reverse("admin:index"))

    # PRUEBA: comprueba que menu y paneles no enlazan al administrador de django.
    def test_menu_y_paneles_no_enlazan_al_administrador_de_django(self):
        for usuario in ["operador", "mantencion", "bodega", "hseq", "admin"]:  # Repite la comprobación para cada usuario
            c = self.entrar(usuario)  # Usa el ayudante entrar de esta clase de pruebas
            for nombre in ["panel", "lista_activos", "ayuda"]:  # Repite la comprobación para cada nombre
                # Comprueba que la página NO muestre 'href="/admin/'.
                self.assertNotContains(c.get(reverse(nombre)), 'href="/admin/', msg_prefix=f"{usuario} {nombre}")
        # Inicia sesión como 'admin'.
        r = self.entrar("admin").get(reverse("panel"))
        # Repite la comprobación para cada texto
        for texto in ["Registrar equipo", "Contratos", "Tipos de equipo", "Tipos de documento", "Auditoría"]:
            # Comprueba que la página muestre el texto esperado.
            self.assertContains(r, texto)

    # PRUEBA: comprueba que auditoria se consulta filtra y descarga.
    def test_auditoria_se_consulta_filtra_y_descarga(self):
        # Inicia sesión como 'admin'.
        c = self.entrar("admin")
        # Envía (POST) el formulario de la página 'catalogo'
        c.post(reverse("catalogo", args=["contratos"]), {"numero": "CT-77", "denominacion": "PUERTO"})
        r = c.get(reverse("auditoria"), {"operacion": "Crear contrato"})  # Abre (GET) la página 'auditoria'
        # Comprueba que la página MUESTRE "PUERTO (CT-77)".
        self.assertContains(r, "PUERTO (CT-77)")
        r = c.get(reverse("auditoria"), {"q": "no-existe-nada"})  # Abre (GET) la página 'auditoria'
        # Comprueba que la página MUESTRE "No hay registros con esos filtros".
        self.assertContains(r, "No hay registros con esos filtros")
        r = c.get(reverse("auditoria"), {"formato": "csv"})  # Abre (GET) la página 'auditoria'
        # Comprueba que r['Content-Type'] sea igual a 'text/csv; charset=utf-8'
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        # Comprueba que 'PUERTO (CT-77)' esté en r.content.decode('utf-8-sig')
        self.assertIn("PUERTO (CT-77)", r.content.decode("utf-8-sig"))

    # PRUEBA: comprueba que ayuda para cada rol.
    def test_ayuda_para_cada_rol(self):
        # Revisa el texto de ayuda de cada rol
        for usuario, texto in [("operador", "entregar el equipo"), ("mantencion", "órdenes de trabajo"),
                               ("bodega", "repuestos y costos"), ("hseq", "revisión de documentos"),
                               ("admin", "configurar el sistema")]:
            # Comprueba que la página muestre el texto esperado.
            self.assertContains(self.entrar(usuario).get(reverse("ayuda")), texto, msg_prefix=usuario)

    # PRUEBA: comprueba que lista de equipos se filtra.
    def test_lista_de_equipos_se_filtra(self):
        # Inicia sesión como 'mantencion'.
        c = self.entrar("mantencion")
        r = c.get(reverse("lista_activos"), {"q": "CM-01"})  # Abre (GET) la página 'lista_activos'
        # Comprueba que la página MUESTRE "CM-01".
        self.assertContains(r, "CM-01")
        # Comprueba que la página NO muestre "GR-03".
        self.assertNotContains(r, "GR-03")
        r = c.get(reverse("lista_activos"), {"estado": "bloqueado"})  # Abre (GET) la página 'lista_activos'
        # Comprueba que la página MUESTRE "CT-07".
        self.assertContains(r, "CT-07")
        # Comprueba que la página NO muestre ">CM-01<".
        self.assertNotContains(r, ">CM-01<")


# ===========================================================================
# C · Documentos y control HSEQ
# ===========================================================================
# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ09a12Documentos (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Pruebas del ciclo de documentos: subida, revisión HSEQ, vencimiento y bloqueo del equipo.
class PruebasRQ09a12Documentos(DatosDemo):
    """Indicadores 9 a 12 (RQ-09 a RQ-12)."""

    # ¿POR QUÉ ASÍ? Ayudante para subir un documento como Administración desde la pantalla (con el formulario real).
    def subir(self, archivo=None, **kw):  # Ayudante subir: prepara datos o pasos que se repiten
        # Prepara datos para la prueba
        datos = {"tipo": TipoDocumento.objects.get(nombre="SOAP").pk, "archivo": archivo or pdf_subido(),
                 "fecha_emision": HOY().isoformat(), "fecha_vencimiento": (HOY() + timedelta(days=365)).isoformat()}
        datos.update(kw)  # Reemplaza solo los campos que esta prueba quiere cambiar
        # Como 'admin', envía el formulario de la página 'documentos_activo'
        return self.entrar("admin").post(reverse("documentos_activo", args=[self.camioneta2.pk]), datos,
                                         HTTP_USER_AGENT="Mozilla/5.0 (Linux; Android 14) Mobile", follow=True)

    # PRUEBA: comprueba que ind9 sube documento pdf o foto con fechas.
    def test_ind9_sube_documento_pdf_o_foto_con_fechas(self):
        r = self.subir()  # Usa el ayudante subir de esta clase de pruebas
        # Comprueba que la página MUESTRE "pendiente de revisión por HSEQ".
        self.assertContains(r, "pendiente de revisión por HSEQ")
        # Consulta registros de DocumentoEquipo
        doc = DocumentoEquipo.objects.filter(activo=self.camioneta2, estado="pendiente").latest("subido_en")
        # Comprueba que doc.fecha_emision sea igual a HOY()
        self.assertEqual(doc.fecha_emision, HOY())
        self.subir(archivo=imagen_png("soap.png"))  # Usa el ayudante subir de esta clase de pruebas
        # Comprueba que DocumentoEquipo.objects.filter(activo=self.camioneta2, estado='pendiente').count() sea igual a 2
        self.assertEqual(DocumentoEquipo.objects.filter(activo=self.camioneta2, estado="pendiente").count(), 2)

    # PRUEBA: comprueba que ind9 formulario usable en telefono.
    def test_ind9_formulario_usable_en_telefono(self):
        # Inicia sesión como 'admin'.
        r = self.entrar("admin").get(reverse("documentos_activo", args=[self.camioneta2.pk]))
        # Comprueba que la página MUESTRE 'accept="image/*,application/pdf"'.
        self.assertContains(r, 'accept="image/jpeg,image/png,image/webp,application/pdf"')
        # Comprueba que la página MUESTRE 'type="date"'.
        self.assertContains(r, 'type="date"')

    # PRUEBA: comprueba que ind9 rechaza archivo invalido y fechas incoherentes.
    def test_ind9_rechaza_archivo_invalido_y_fechas_incoherentes(self):
        # Usa el ayudante subir de esta clase de pruebas
        r = self.subir(archivo=SimpleUploadedFile("x.pdf", b"MZ no es un pdf"))
        # Comprueba que la página MUESTRE "Suba un PDF o una foto (JPG, PNG o WEBP)".
        self.assertContains(r, "Suba un PDF o una foto (JPG, PNG o WEBP)")
        # Usa el ayudante subir de esta clase de pruebas
        r = self.subir(fecha_vencimiento=(HOY() - timedelta(days=1)).isoformat())
        # Comprueba que la página MUESTRE "El vencimiento no puede ser anterior a la emisión".
        self.assertContains(r, "El vencimiento no puede ser anterior a la emisión")

    # PRUEBA: comprueba que ind10 hseq revisa siempre con motivo y administracion lo ve.
    def test_ind10_hseq_revisa_siempre_con_motivo_y_administracion_lo_ve(self):
        # Pide la página (GET) con el navegador de prueba
        doc = DocumentoEquipo.objects.get(activo=self.camion_bloqueado, estado="pendiente")
        # Inicia sesión como 'hseq'.
        c = self.entrar("hseq")
        # Envía (POST) el formulario de la página 'revisar_documento'
        r = c.post(reverse("revisar_documento", args=[doc.pk]), {"decision": "observado", "motivo": ""})
        # Comprueba que la página MUESTRE "Escriba el motivo".
        self.assertContains(r, "Escriba el motivo")
        # Envía (POST) el formulario de la página 'revisar_documento'
        c.post(reverse("revisar_documento", args=[doc.pk]), {"decision": "observado", "motivo": "Foto ilegible en la fecha"})
        doc.refresh_from_db()  # Vuelve a leer doc desde la base para ver lo que quedó guardado
        # Comprueba que (doc.estado, doc.motivo) sea igual a ('observado', 'Foto ilegible en la fecha')
        self.assertEqual((doc.estado, doc.motivo), ("observado", "Foto ilegible en la fecha"))
        # Comprueba que la página MUESTRE "Foto ilegible en la fecha".
        self.assertContains(self.entrar("admin").get(reverse("panel")), "Foto ilegible en la fecha")
        # Comprueba que la página muestre el texto esperado.
        self.assertContains(self.entrar("admin").get(reverse("documentos_activo", args=[doc.activo.pk])), "Foto ilegible en la fecha")
        # Aprobar también exige motivo y queda el historial de revisiones
        c.post(reverse("revisar_documento", args=[doc.pk]), {"decision": "aprobado", "motivo": "Nueva foto legible"})
        # Comprueba que doc.revisiones.count() sea igual a 2
        self.assertEqual(doc.revisiones.count(), 2)

    # PRUEBA: comprueba que ind10 solo hseq revisa.
    def test_ind10_solo_hseq_revisa(self):
        # Pide la página (GET) con el navegador de prueba
        doc = DocumentoEquipo.objects.get(activo=self.camion_bloqueado, estado="pendiente")
        for usuario in ["admin", "mantencion", "operador", "bodega"]:  # Repite la comprobación para cada usuario
            # Usa el ayudante entrar de esta clase de pruebas
            r = self.entrar(usuario).post(reverse("revisar_documento", args=[doc.pk]), {"decision": "aprobado", "motivo": "x"})
            # Comprueba que r.status_code sea igual a 403
            self.assertEqual(r.status_code, 403, usuario)

    # PRUEBA: comprueba que ind11 equipo sin documentos vigentes no se asigna.
    def test_ind11_equipo_sin_documentos_vigentes_no_se_asigna(self):
        # Comprueba que self.camion_bloqueado.estado sea igual a 'bloqueado'
        self.assertEqual(self.camion_bloqueado.estado, "bloqueado")
        # Lo de adentro DEBE fallar con ValidationError (si no falla, la prueba falla)
        with self.assertRaises(ValidationError) as e:
            # Ejecuta la regla de negocio servicios.crear_asignacion
            servicios.crear_asignacion(self.camion_bloqueado, self.norte, HOY(), HOY() + timedelta(days=5), self.admin)
        # Comprueba que 'Revisión técnica' esté en str(e.exception)
        self.assertIn("Revisión técnica", str(e.exception))
        # Al aprobar la revisión técnica nueva, el equipo se desbloquea y ya se puede asignar
        doc = DocumentoEquipo.objects.get(activo=self.camion_bloqueado, estado="pendiente")
        # Como 'hseq', envía el formulario de la página 'revisar_documento'
        self.entrar("hseq").post(reverse("revisar_documento", args=[doc.pk]), {"decision": "aprobado", "motivo": "Vigente"})
        # Vuelve a leer self.camion_bloqueado desde la base para ver lo que quedó guardado
        self.camion_bloqueado.refresh_from_db()
        # Comprueba que self.camion_bloqueado.estado sea igual a 'disponible'
        self.assertEqual(self.camion_bloqueado.estado, "disponible")
        # Ejecuta la regla de negocio servicios.crear_asignacion
        servicios.crear_asignacion(self.camion_bloqueado, self.norte, HOY(), HOY() + timedelta(days=5), self.admin)

    # PRUEBA: comprueba que ind11 documento que vence dentro del periodo impide asignar.
    def test_ind11_documento_que_vence_dentro_del_periodo_impide_asignar(self):
        with self.assertRaises(ValidationError) as e:   # SOAP de CM-02 vence en 20 días
            # Ejecuta la regla de negocio servicios.crear_asignacion
            servicios.crear_asignacion(self.camioneta2, self.norte, HOY() + timedelta(days=50), HOY() + timedelta(days=60), self.admin)
        # Comprueba que 'SOAP' esté en str(e.exception)
        self.assertIn("SOAP", str(e.exception))

    # PRUEBA: comprueba que ind11 al vencer queda bloqueado y suspende asignaciones futuras.
    def test_ind11_al_vencer_queda_bloqueado_y_suspende_asignaciones_futuras(self):
        # Crea un registro de Asignacion de prueba
        futura = Asignacion.objects.create(activo=self.camioneta2, contrato=self.sur, desde=HOY() + timedelta(days=46),
                                           hasta=HOY() + timedelta(days=50), creada_por=self.admin)
        # Prepara operador_sur para la prueba
        operador_sur = User.objects.create_user("op_sur", email="opsur@siga-emse.test", password="Clave-Segura-26")
        # El operador del sur recibe el mismo rol
        operador_sur.groups.add(*User.objects.get(username="operador").groups.all())
        # Crea un registro de PerfilUsuario de prueba
        PerfilUsuario.objects.create(usuario=operador_sur, rut="7654321-6").contratos.add(self.sur)
        dia_despues = HOY() + timedelta(days=21)        # el SOAP vence en 20 días
        servicios.revisar_documentos(dia_despues)  # Ejecuta la regla de negocio servicios.revisar_documentos
        self.camioneta2.refresh_from_db()  # Vuelve a leer self.camioneta2 desde la base para ver lo que quedó guardado
        futura.refresh_from_db()  # Vuelve a leer futura desde la base para ver lo que quedó guardado
        # Comprueba que self.camioneta2.estado sea igual a 'bloqueado'
        self.assertEqual(self.camioneta2.estado, "bloqueado")
        # Comprueba que futura.estado sea igual a 'suspendida'
        self.assertEqual(futura.estado, "suspendida")
        # Comprueba que 'SOAP vencido' esté en futura.motivo_suspension
        self.assertIn("SOAP vencido", futura.motivo_suspension)
        # Comprueba que el registro SÍ exista en la base de datos.
        self.assertTrue(Aviso.objects.filter(usuario=operador_sur, evento=4, titulo__contains="suspendida").exists())

    # PRUEBA: comprueba que ind12 documento que vence en 30 dias avisa a administracion y hseq.
    def test_ind12_documento_que_vence_en_30_dias_avisa_a_administracion_y_hseq(self):
        servicios.revisar_documentos()  # Ejecuta la regla de negocio servicios.revisar_documentos
        # Prepara destinatarios usando set
        destinatarios = set(Aviso.objects.filter(evento=7, titulo__contains="por vencer").values_list("usuario__username", flat=True))
        # Comprueba que destinatarios sea igual a {'admin', 'hseq'}
        self.assertEqual(destinatarios, {"admin", "hseq"})
        correos = [m for m in mail.outbox if "por vencer" in m.subject]  # Prepara correos para la prueba
        # Comprueba que {d for m in correos for d in m.to} sea igual a {'admin@siga-emse.test', 'hseq@siga-emse.test'}
        self.assertEqual({d for m in correos for d in m.to}, {"admin@siga-emse.test", "hseq@siga-emse.test"})
        # No se repite el aviso al volver a ejecutar la tarea
        mail.outbox = []
        servicios.revisar_documentos()  # Ejecuta la regla de negocio servicios.revisar_documentos
        # Comprueba que sea FALSO: [m for m in mail.outbox if 'por vencer' in m.subject]
        self.assertFalse([m for m in mail.outbox if "por vencer" in m.subject])

    # PRUEBA: comprueba que ind12 documento que vence en 31 dias aun no avisa.
    def test_ind12_documento_que_vence_en_31_dias_aun_no_avisa(self):
        servicios.revisar_documentos(HOY() - timedelta(days=11))   # SOAP de CM-02 vence en 31 días desde esa fecha
        # Comprueba que el registro NO se haya guardado en la base de datos.
        self.assertFalse(Aviso.objects.filter(evento=7, titulo__contains="por vencer", titulo__endswith="CM-02").exists())


# ===========================================================================
# D · Consulta de flota
# ===========================================================================
# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ13y14Flota (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se comprueba que TODOS los resultados cumplen TODOS los filtros (no solo algunos) y que las
# sugerencias aparecen cuando no hay resultados.
class PruebasRQ13y14Flota(DatosDemo):
    """Indicadores 13 y 14 (RQ-13, RQ-14): todos los resultados cumplen todos los filtros; orden explicado;
    sugerencias aparte cuando no hay resultados."""

    # ¿POR QUÉ ASÍ? Ayudante para ejecutar la consulta de flota con filtros por GET, igual que el navegador.
    def buscar(self, **filtros):  # Ayudante buscar: prepara datos o pasos que se repiten
        return self.entrar("admin").get(reverse("consulta_flota"), filtros)  # Como 'admin', abre la página 'consulta_flota'

    # PRUEBA: comprueba que ind13 todos los resultados cumplen todos los filtros.
    def test_ind13_todos_los_resultados_cumplen_todos_los_filtros(self):
        call_command("cargar_flota_emse", stdout=io.StringIO())  # Ejecuta el comando 'python manage.py cargar_flota_emse'
        desde, hasta = HOY() + timedelta(days=160), HOY() + timedelta(days=170)  # Prepara desde y hasta
        # Prepara casos para la prueba
        casos = [
            {"tipo": tipo("Camioneta").pk},
            {"contrato": Contrato.objects.get(denominacion="MANIOBRAS").pk},
            {"estado": "disponible"},
            {"tipo": tipo("Grúa").pk, "contrato": Contrato.objects.get(denominacion="MANIOBRAS").pk, "estado": "disponible"},
            {"desde": desde.isoformat(), "hasta": hasta.isoformat()},
            {"tipo": tipo("Camioneta").pk, "desde": (HOY() + timedelta(days=155)).isoformat(),
             "hasta": (HOY() + timedelta(days=160)).isoformat()},
        ]
        for filtros in casos:  # Repite la comprobación para cada filtros
            resultados = list(self.buscar(**filtros).context["resultados"])  # Prepara resultados usando list
            # Comprueba que sea VERDADERO: resultados  →  filtros
            self.assertTrue(resultados, filtros)
            for a in resultados:  # Repite la comprobación para cada a
                if "tipo" in filtros:  # Condición del caso
                    # Comprueba que a.tipo_id sea igual a filtros['tipo']
                    self.assertEqual(a.tipo_id, filtros["tipo"], filtros)
                if "contrato" in filtros:  # Condición del caso
                    # Comprueba que a.contrato_id sea igual a filtros['contrato']
                    self.assertEqual(a.contrato_id, filtros["contrato"], filtros)
                if "estado" in filtros:  # Condición del caso
                    # Comprueba que a.estado sea igual a filtros['estado']
                    self.assertEqual(a.estado, filtros["estado"], filtros)
                if "desde" in filtros:  # Condición del caso
                    d, h = date.fromisoformat(filtros["desde"]), date.fromisoformat(filtros["hasta"])  # Prepara d y h
                    # Comprueba que a.estado sea igual a 'disponible'
                    self.assertEqual(a.estado, "disponible")
                    # Comprueba que el registro NO se haya guardado en la base de datos.
                    self.assertFalse(a.asignaciones.filter(estado="vigente", desde__lte=h, hasta__gte=d).exists(), a)
                    # Comprueba que sea FALSO: a.tiene_ot_abierta
                    self.assertFalse(a.tiene_ot_abierta)
                    # Comprueba que a.documentos_faltantes(d, h) sea igual a []
                    self.assertEqual(a.documentos_faltantes(d, h), [])

    # PRUEBA: comprueba que ind13 equipo asignado en esas fechas no aparece.
    def test_ind13_equipo_asignado_en_esas_fechas_no_aparece(self):
        # Usa el ayudante buscar de esta clase de pruebas
        r = self.buscar(desde=HOY().isoformat(), hasta=(HOY() + timedelta(days=5)).isoformat())
        codigos = {a.codigo for a in r.context["resultados"]}  # Prepara codigos para la prueba
        # Comprueba que 'CM-01' NO esté en codigos
        self.assertNotIn("CM-01", codigos)     # asignado a FAENA NORTE
        # Comprueba que 'CT-02' NO esté en codigos
        self.assertNotIn("CT-02", codigos)     # OT abierta
        # Comprueba que 'CT-07' NO esté en codigos
        self.assertNotIn("CT-07", codigos)     # bloqueado

    # PRUEBA: comprueba que ind14 criterio de orden explicado y aplicado.
    def test_ind14_criterio_de_orden_explicado_y_aplicado(self):
        r = self.buscar(estado="")  # Usa el ayudante buscar de esta clase de pruebas
        # Comprueba que la página MUESTRE "Orden de los resultados".
        self.assertContains(r, "Orden de los resultados")
        lista = list(r.context["resultados"])  # Prepara lista usando list
        # Prepara claves para la prueba
        claves = [(0 if a.estado == "disponible" else 1, -a.margen, a.codigo) for a in lista]
        # Comprueba que claves sea igual a sorted(claves)
        self.assertEqual(claves, sorted(claves))

    # PRUEBA: comprueba que ind14 sin resultados ofrece sugerencias aparte.
    def test_ind14_sin_resultados_ofrece_sugerencias_aparte(self):
        # Usa el ayudante buscar de esta clase de pruebas
        r = self.buscar(tipo=tipo("Camioneta").pk, contrato=self.norte.pk,
                        desde=HOY().isoformat(), hasta=(HOY() + timedelta(days=5)).isoformat())
        # Comprueba que sea FALSO: r.context['resultados']
        self.assertFalse(r.context["resultados"])
        # Comprueba que la página MUESTRE "Ningún equipo cumple todos los filtros".
        self.assertContains(r, "Ningún equipo cumple todos los filtros")
        # Comprueba que la página MUESTRE 'id="sugerencia-fechas"'.
        self.assertContains(r, 'id="sugerencia-fechas"')
        # Comprueba que la página MUESTRE 'id="sugerencia-contrato"'.
        self.assertContains(r, 'id="sugerencia-contrato"')
        # Comprueba que sea VERDADERO: r.context['sugerencias_fechas']
        self.assertTrue(r.context["sugerencias_fechas"])              # CM-01 queda libre más adelante

    # PRUEBA: comprueba que ind14 sugiere mismo tipo en otro contrato.
    def test_ind14_sugiere_mismo_tipo_en_otro_contrato(self):
        # Usa el ayudante buscar de esta clase de pruebas
        r = self.buscar(tipo=tipo("Camioneta").pk, contrato=self.norte.pk, estado="bloqueado")
        # Comprueba que sea FALSO: r.context['resultados']
        self.assertFalse(r.context["resultados"])
        # Usa el ayudante buscar de esta clase de pruebas
        r = self.buscar(tipo=tipo("Grúa horquilla").pk, contrato=self.sur.pk)
        # Comprueba que sea FALSO: r.context['resultados']
        self.assertFalse(r.context["resultados"])
        # Comprueba que sea VERDADERO: all((a.tipo.nombre == 'Grúa horquilla' for a in r.context['sugerencias_contrato']))
        self.assertTrue(all(a.tipo.nombre == "Grúa horquilla" for a in r.context["sugerencias_contrato"]))
        # Comprueba que sea VERDADERO: r.context['sugerencias_contrato']
        self.assertTrue(r.context["sugerencias_contrato"])


# ===========================================================================
# E · Asignación, reporte de entrega y orden de trabajo
# ===========================================================================
# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ15Asignacion (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se prueba cada motivo por el que un equipo NO se puede asignar (estado, documentos, OT abierta) y el
# caso correcto.
class PruebasRQ15Asignacion(DatosDemo):
    """Indicador 15 (RQ-15): solo se asignan equipos disponibles, con documentos vigentes y sin OT abierta."""

    # Ayudante asignar: prepara datos o pasos que se repiten
    # ¿POR QUÉ ASÍ? Ayudante que llama directamente a servicios.crear_asignacion (la regla), sin pasar por la
    # pantalla.
    def asignar(self, activo, desde=None, hasta=None, contrato=None):
        desde = desde or HOY() + timedelta(days=100)  # Prepara desde para la prueba
        hasta = hasta or desde + timedelta(days=10)  # Prepara hasta para la prueba
        # Como 'admin', envía el formulario de la página 'asignaciones'
        return self.entrar("admin").post(reverse("asignaciones"), {
            "activo": activo.pk, "contrato": (contrato or self.sur).pk, "desde": desde.isoformat(), "hasta": hasta.isoformat()},
            follow=True)

    # PRUEBA: comprueba que asigna equipo disponible y avisa a operadores.
    def test_asigna_equipo_disponible_y_avisa_a_operadores(self):
        r = self.asignar(self.grua)  # Usa el ayudante asignar de esta clase de pruebas
        # Comprueba que la página MUESTRE "quedó asignado".
        self.assertContains(r, "quedó asignado")
        # Comprueba que el registro SÍ exista en la base de datos.
        self.assertTrue(Asignacion.objects.filter(activo=self.grua, contrato=self.sur).exists())

    # PRUEBA: comprueba que rechaza equipo con ot abierta.
    def test_rechaza_equipo_con_ot_abierta(self):
        r = self.asignar(self.ot_gr01.activo)  # Usa el ayudante asignar de esta clase de pruebas
        # Comprueba que la página MUESTRE "orden de trabajo abierta".
        self.assertContains(r, "orden de trabajo abierta")

    # PRUEBA: comprueba que rechaza equipo bloqueado por documentos.
    def test_rechaza_equipo_bloqueado_por_documentos(self):
        r = self.asignar(self.camion_bloqueado)  # Usa el ayudante asignar de esta clase de pruebas
        # Comprueba que la página MUESTRE "no tiene aprobados y vigentes".
        self.assertContains(r, "no tiene aprobados y vigentes")

    # PRUEBA: comprueba que rechaza fechas pasadas o invertidas.
    def test_rechaza_fechas_pasadas_o_invertidas(self):
        # Comprueba que la página muestre el texto esperado.
        self.assertContains(self.asignar(self.grua, HOY() - timedelta(days=1)), "fecha pasada")
        # Comprueba que la página muestre el texto esperado.
        self.assertContains(self.asignar(self.grua, HOY() + timedelta(days=10), HOY() + timedelta(days=5)), "no puede ser anterior")

    # PRUEBA: comprueba que solo administracion asigna.
    def test_solo_administracion_asigna(self):
        for usuario in ["operador", "mantencion", "bodega", "hseq"]:  # Repite la comprobación para cada usuario
            # Comprueba que self.entrar(usuario).get(reverse('asignaciones')).status_code sea igual a 403
            self.assertEqual(self.entrar(usuario).get(reverse("asignaciones")).status_code, 403, usuario)


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ16SinSolape (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Solape probado en secuencia: la segunda asignación que se cruza con la primera es rechazada.
class PruebasRQ16SinSolape(DatosDemo):
    """Indicador 16 (RQ-16): dos asignaciones solapadas del mismo equipo no quedan registradas."""

    # PRUEBA: comprueba que solape rechazado por la aplicacion.
    def test_solape_rechazado_por_la_aplicacion(self):
        # Ejecuta la regla de negocio servicios.crear_asignacion
        servicios.crear_asignacion(self.grua, self.sur, HOY() + timedelta(days=100), HOY() + timedelta(days=110), self.admin)
        # Lo de adentro DEBE fallar con ValidationError (si no falla, la prueba falla)
        with self.assertRaises(ValidationError) as e:
            # Ejecuta la regla de negocio servicios.crear_asignacion
            servicios.crear_asignacion(self.grua, self.norte, HOY() + timedelta(days=105), HOY() + timedelta(days=120), self.admin)
        # Comprueba que 'Se solapa' esté en str(e.exception)
        self.assertIn("Se solapa", str(e.exception))
        # Rangos contiguos sí se permiten
        servicios.crear_asignacion(self.grua, self.norte, HOY() + timedelta(days=111), HOY() + timedelta(days=120), self.admin)

    # PRUEBA: comprueba que solape rechazado por la base de datos.
    def test_solape_rechazado_por_la_base_de_datos(self):
        """Aunque dos solicitudes pasen la validación a la vez, la base de datos rechaza la segunda."""
        # Crea un registro de Asignacion de prueba
        Asignacion.objects.create(activo=self.grua, contrato=self.sur, desde=HOY() + timedelta(days=100),
                                  hasta=HOY() + timedelta(days=110), creada_por=self.admin)
        # Lo de adentro DEBE fallar con IntegrityError (si no falla, la prueba falla)
        with self.assertRaises(IntegrityError), transaction.atomic():
            # Crea un registro de Asignacion de prueba
            Asignacion.objects.create(activo=self.grua, contrato=self.norte, desde=HOY() + timedelta(days=110),
                                      hasta=HOY() + timedelta(days=115), creada_por=self.admin)
        # Una suspendida no bloquea, y una actualización que provoca solape también se rechaza
        otra = Asignacion.objects.create(activo=self.grua, contrato=self.norte, desde=HOY() + timedelta(days=200),
                                         hasta=HOY() + timedelta(days=210), creada_por=self.admin)
        # Lo de adentro DEBE fallar con IntegrityError (si no falla, la prueba falla)
        with self.assertRaises(IntegrityError), transaction.atomic():
            # Cambia datos de Asignacion directo en la base para preparar el caso
            Asignacion.objects.filter(pk=otra.pk).update(desde=HOY() + timedelta(days=105))


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ16Concurrencia (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? TransactionTestCase (y no TestCase) porque los hilos necesitan ver datos realmente guardados en la
# base: TestCase envuelve todo en una transacción que los otros hilos no ven. Así se prueba que la BASE (trigger de la
# migración 0007) impide el solape aunque dos solicitudes lleguen a la vez.
@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class PruebasRQ16Concurrencia(TransactionTestCase):
    """Indicador 16 (RQ-16): las solicitudes se envían AL MISMO TIEMPO desde hilos distintos."""

    # Se ejecuta ANTES de cada prueba del grupo.
    # ¿POR QUÉ ASÍ? En TransactionTestCase la base se vacía después de cada prueba, por eso la demo se carga en setUp.
    def setUp(self):
        call_command("cargar_demo", stdout=io.StringIO())  # Ejecuta el comando 'python manage.py cargar_demo'

    # PRUEBA: comprueba que asignaciones simultaneas solo registra una.
    def test_asignaciones_simultaneas_solo_registra_una(self):
        grua = Activo.objects.get(codigo="GR-03")  # Pide la página (GET) con el navegador de prueba
        admin = User.objects.get(username="admin")  # Pide la página (GET) con el navegador de prueba
        contratos = list(Contrato.objects.all()[:2])  # Prepara contratos usando list
        desde, hasta = HOY() + timedelta(days=100), HOY() + timedelta(days=110)  # Prepara desde y hasta
        barrera = threading.Barrier(6)  # Prepara barrera para la prueba
        resultados = []  # Prepara resultados para la prueba

        def intentar(i):  # Función de apoyo intentar
            try:  # Intenta lo siguiente
                barrera.wait()  # Llama a barrera.wait
                # Ejecuta la regla de negocio servicios.crear_asignacion
                servicios.crear_asignacion(grua, contratos[i % 2], desde, hasta, admin)
                resultados.append("ok")  # Llama a resultados.append
            except ValidationError:
                resultados.append("rechazada")  # Llama a resultados.append
            finally:
                connection.close()  # Llama a connection.close

        hilos = [threading.Thread(target=intentar, args=(i,)) for i in range(6)]  # Prepara hilos para la prueba
        for h in hilos:  # Repite la comprobación para cada h
            h.start()  # Llama a h.start
        for h in hilos:  # Repite la comprobación para cada h
            h.join()  # Llama a h.join
        # Comprueba que resultados.count('ok') sea igual a 1
        self.assertEqual(resultados.count("ok"), 1, resultados)
        # Comprueba que resultados.count('rechazada') sea igual a 5
        self.assertEqual(resultados.count("rechazada"), 5, resultados)
        # Comprueba que Asignacion.objects.filter(activo=grua, desde=desde).count() sea igual a 1
        self.assertEqual(Asignacion.objects.filter(activo=grua, desde=desde).count(), 1)


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ17ReporteEntrega (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Pruebas del reporte de entrega como lo usa el operador: lectura, fotos, lectura menor con
# justificación, falla que crea OT correctiva y reenvío del mismo formulario sin duplicar.
class PruebasRQ17ReporteEntrega(DatosDemo):
    """Indicador 17 (RQ-17): desde el teléfono guarda lectura y fotos; lectura menor sin justificación se
    rechaza y no reduce la vigente; un reporte con falla crea su OT correctiva enlazada."""

    # Ayudante: envía un reporte de entrega con los datos indicados.
    # ¿POR QUÉ ASÍ? Ayudante que envía el reporte con un uuid_envio nuevo (como lo hace app.js) para poder probar
    # también el reenvío con el MISMO uuid.
    def enviar(self, cliente, **kw):
        # Prepara datos para la prueba
        datos = {"activo": self.camioneta.pk, "valor": 9700, "condicion": "operativo",
                 "observaciones": "", "justificacion": "", "uuid_envio": str(uuid.uuid4())}
        datos.update(kw)  # Reemplaza solo los campos que esta prueba quiere cambiar
        return cliente.post(reverse("reporte_entrega"), datos, follow=True)  # Devuelve el resultado al que llamó

    # PRUEBA: comprueba que reporte valido guarda actualiza y audita.
    def test_PR03a_reporte_valido_guarda_actualiza_y_audita(self):
        # Inicia sesión como 'operador'.
        r = self.enviar(self.entrar("operador"), fotos=[imagen_png()])
        # Comprueba que la página MUESTRE "se registró correctamente".
        self.assertContains(r, "se registró correctamente")
        self.camioneta.refresh_from_db()  # Vuelve a leer self.camioneta desde la base para ver lo que quedó guardado
        # Comprueba que self.camioneta.lectura_actual sea igual a 9700
        self.assertEqual(self.camioneta.lectura_actual, 9700)
        # Comprueba que FotoLectura.objects.filter(lectura__valor=9700).count() sea igual a 1
        self.assertEqual(FotoLectura.objects.filter(lectura__valor=9700).count(), 1)
        # Comprueba que el registro SÍ exista en la base de datos.
        self.assertTrue(RegistroAuditoria.objects.filter(operacion="Registrar lectura", usuario__username="operador").exists())

    # PRUEBA: comprueba que mismo envio repetido no se duplica.
    def test_PR03b_mismo_envio_repetido_no_se_duplica(self):
        # Inicia sesión como 'operador'.
        c, token = self.entrar("operador"), str(uuid.uuid4())
        self.enviar(c, uuid_envio=token)  # Usa el ayudante enviar de esta clase de pruebas
        r = self.enviar(c, uuid_envio=token)  # Usa el ayudante enviar de esta clase de pruebas
        # Comprueba que la página MUESTRE "ya había sido registrado".
        self.assertContains(r, "ya había sido registrado")
        # Comprueba que Lectura.objects.filter(uuid_envio=token).count() sea igual a 1
        self.assertEqual(Lectura.objects.filter(uuid_envio=token).count(), 1)

    # PRUEBA: comprueba que lectura menor sin justificacion se rechaza junto al campo.
    def test_lectura_menor_sin_justificacion_se_rechaza_junto_al_campo(self):
        # Inicia sesión como 'operador'.
        r = self.enviar(self.entrar("operador"), valor=9000, observaciones="Texto que no se pierde")
        # Comprueba que la página MUESTRE "es menor que la vigente".
        self.assertContains(r, "es menor que la vigente")
        # Comprueba que la página MUESTRE "campo-error".
        self.assertContains(r, "campo-error")
        # Comprueba que la página MUESTRE "Texto que no se pierde".
        self.assertContains(r, "Texto que no se pierde")      # RN-02: no se borra lo escrito
        # Comprueba que la página NO muestre "Traceback".
        self.assertNotContains(r, "Traceback")
        # Comprueba que el registro NO se haya guardado en la base de datos.
        self.assertFalse(Lectura.objects.filter(valor=9000).exists())

    # PRUEBA: comprueba que lectura menor con justificacion no reduce la vigente.
    def test_PR02g_lectura_menor_con_justificacion_no_reduce_la_vigente(self):
        # Usa el ayudante enviar de esta clase de pruebas
        self.enviar(self.entrar("operador"), valor=9000, justificacion="Cambio de odómetro")
        self.camioneta.refresh_from_db()  # Vuelve a leer self.camioneta desde la base para ver lo que quedó guardado
        # Comprueba que self.camioneta.lectura_actual sea igual a 9620
        self.assertEqual(self.camioneta.lectura_actual, 9620)
        # Comprueba que el registro SÍ exista en la base de datos.
        self.assertTrue(Lectura.objects.filter(valor=9000, justificacion="Cambio de odómetro").exists())

    # PRUEBA: comprueba que falla crea ot correctiva enlazada al reporte.
    def test_PR05c_falla_crea_ot_correctiva_enlazada_al_reporte(self):
        # Inicia sesión como 'operador'.
        r = self.enviar(self.entrar("operador"), condicion="falla", observaciones="Fuga de aceite")
        lectura = Lectura.objects.get(observaciones="Fuga de aceite")  # Pide la página (GET) con el navegador de prueba
        ot = OrdenTrabajo.objects.get(lectura_origen=lectura)  # Pide la página (GET) con el navegador de prueba
        # Comprueba que (ot.tipo, ot.diagnostico, ot.contrato) sea igual a ('correctiva', 'Fuga de aceite', self.norte)
        self.assertEqual((ot.tipo, ot.diagnostico, ot.contrato), ("correctiva", "Fuga de aceite", self.norte))
        # Comprueba que la página MUESTRE f"Se creó la orden {ot.numero}".
        self.assertContains(r, f"Se creó la orden {ot.numero}")
        self.camioneta.refresh_from_db()  # Vuelve a leer self.camioneta desde la base para ver lo que quedó guardado
        # Comprueba que self.camioneta.estado sea igual a 'mantencion'
        self.assertEqual(self.camioneta.estado, "mantencion")

    # PRUEBA: comprueba que pantalla pensada para telefono.
    def test_pantalla_pensada_para_telefono(self):
        # Inicia sesión como 'operador'.
        r = self.entrar("operador").get(reverse("reporte_entrega"))
        # Comprueba que la página MUESTRE 'name="viewport" content="width=device-width, initial-scale=1"'.
        self.assertContains(r, 'name="viewport" content="width=device-width, initial-scale=1"')
        # Comprueba que el campo de fotos pida JPG/PNG/WEBP (el celular ofrece la cámara y el iPhone convierte HEIC a JPG).
        self.assertContains(r, 'accept="image/jpeg,image/png,image/webp"')
        # Comprueba que la página MUESTRE 'inputmode="numeric"'.
        self.assertContains(r, 'inputmode="numeric"')
        # Comprueba que la página MUESTRE "Paso 1 de 3".
        self.assertContains(r, "Paso 1 de 3")


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ18HoraDeCorte (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? La hora de corte se prueba con horas fijas (ej. 19:59 y justo a la hora de corte) pasadas como
# parámetro, sin esperar a que sea de noche.
class PruebasRQ18HoraDeCorte(DatosDemo):
    """Indicador 18 (RQ-18): un equipo asignado sin reporte a la hora de corte genera aviso a mantenimiento."""

    # ¿POR QUÉ ASÍ? Arma un instante en hora de Chile para simular el momento exacto de la revisión.
    def momento(self, hora):  # Ayudante momento: prepara datos o pasos que se repiten
        h, m = map(int, hora.split(":"))  # Prepara h y m
        # Devuelve el resultado al que llamó
        return datetime.combine(HOY(), datetime.min.time().replace(hour=h, minute=m), tzinfo=servicios.zona_chile())

    # PRUEBA: comprueba que antes del corte no avisa.
    def test_antes_del_corte_no_avisa(self):
        # Comprueba que servicios.revisar_jornada(self.momento('19:59')) sea igual a []
        self.assertEqual(servicios.revisar_jornada(self.momento("19:59")), [])

    # PRUEBA: comprueba que despues del corte avisa solo equipos sin reporte.
    def test_despues_del_corte_avisa_solo_equipos_sin_reporte(self):
        # Crea un registro de Lectura de prueba
        Lectura.objects.create(activo=self.grua, valor=215, autor=User.objects.get(username="operador"),
                               fecha=self.momento("18:00"))
        # Prepara avisados para la prueba
        avisados = {a.codigo for a in servicios.revisar_jornada(self.momento(settings.HORA_CORTE))}
        # Comprueba que 'CM-02' esté en avisados
        self.assertIn("CM-02", avisados)
        # Comprueba que 'GR-03' NO esté en avisados
        self.assertNotIn("GR-03", avisados)                  # reportó a las 18:00
        # Comprueba que 'CT-07' NO esté en avisados
        self.assertNotIn("CT-07", avisados)                  # no está asignado
        # Consulta registros de Aviso
        aviso = Aviso.objects.filter(evento=3, usuario__username="mantencion", titulo__contains="CM-02").first()
        # Comprueba que sí haya un valor.
        self.assertIsNotNone(aviso)
        correo = [m for m in mail.outbox if "CM-02 sin reporte" in m.subject][0]  # Prepara correo para la prueba
        # Comprueba que 'mantencion@siga-emse.test' esté en correo.to
        self.assertIn("mantencion@siga-emse.test", correo.to)
        # Comprueba que 'FAENA SUR' esté en correo.body
        self.assertIn("FAENA SUR", correo.body)
        # No se repite en la misma jornada
        # Comprueba que servicios.revisar_jornada(self.momento('21:00')) sea igual a []
        self.assertEqual(servicios.revisar_jornada(self.momento("21:00")), [])

    # PRUEBA: comprueba que comando de tareas programadas.
    def test_comando_de_tareas_programadas(self):
        salida = io.StringIO()  # Prepara salida para la prueba
        # Ejecuta el comando 'python manage.py tareas_programadas'
        call_command("tareas_programadas", ahora=f"{HOY():%Y-%m-%d} 20:30", stdout=salida)
        # Comprueba que 'equipos sin reporte avisados' esté en salida.getvalue()
        self.assertIn("equipos sin reporte avisados", salida.getvalue())


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ19OTPreventiva (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se prueba que un segundo intento no crea otra OT preventiva, que GET no crea nada (solo POST) y que un
# equipo en mantención no se puede asignar.
class PruebasRQ19OTPreventiva(DatosDemo):
    """Indicador 19 (RQ-19): un segundo intento no crea otra OT preventiva; el equipo en mantención no se asigna."""

    # PRUEBA: comprueba que get no crea ot preventiva.
    def test_PR04f_get_no_crea_ot_preventiva(self):
        antes = OrdenTrabajo.objects.count()  # Prepara antes para la prueba
        # Inicia sesión como 'mantencion'.
        r = self.entrar("mantencion").get(reverse("crear_ot_preventiva", args=[self.camioneta.pk]))
        # Comprueba que la página MUESTRE "Crear OT preventiva".
        self.assertContains(r, "Crear OT preventiva")
        # Comprueba que OrdenTrabajo.objects.count() sea igual a antes
        self.assertEqual(OrdenTrabajo.objects.count(), antes)

    # PRUEBA: comprueba que segundo intento no crea otra y equipo queda en mantencion.
    def test_PR04g_segundo_intento_no_crea_otra_y_equipo_queda_en_mantencion(self):
        # Inicia sesión como 'mantencion'.
        c = self.entrar("mantencion")
        url = reverse("crear_ot_preventiva", args=[self.camioneta.pk])  # Prepara url usando reverse
        c.post(url, {"costo_estimado": 150000})  # Pide la página (POST) con el navegador de prueba
        r = c.post(url, {"costo_estimado": 150000}, follow=True)  # Pide la página (POST) con el navegador de prueba
        # Comprueba que OrdenTrabajo.objects.filter(activo=self.camioneta, tipo='preventiva').count() sea igual a 1
        self.assertEqual(OrdenTrabajo.objects.filter(activo=self.camioneta, tipo="preventiva").count(), 1)
        # Comprueba que la página MUESTRE "ya tiene la orden preventiva".
        self.assertContains(r, "ya tiene la orden preventiva")
        self.camioneta.refresh_from_db()  # Vuelve a leer self.camioneta desde la base para ver lo que quedó guardado
        # Comprueba que self.camioneta.estado sea igual a 'mantencion'
        self.assertEqual(self.camioneta.estado, "mantencion")
        # Lo de adentro DEBE fallar con ValidationError (si no falla, la prueba falla)
        with self.assertRaises(ValidationError) as e:
            # Ejecuta la regla de negocio servicios.crear_asignacion
            servicios.crear_asignacion(self.camioneta, self.sur, HOY() + timedelta(days=90), HOY() + timedelta(days=95), self.admin)
        # Comprueba que 'orden de trabajo abierta' esté en str(e.exception)
        self.assertIn("orden de trabajo abierta", str(e.exception))

    # PRUEBA: comprueba que la base de datos impide dos preventivas abiertas.
    def test_la_base_de_datos_impide_dos_preventivas_abiertas(self):
        OrdenTrabajo.objects.create(activo=self.grua, tipo="preventiva")  # Crea un registro de OrdenTrabajo de prueba
        # Lo de adentro DEBE fallar con IntegrityError (si no falla, la prueba falla)
        with self.assertRaises(IntegrityError), transaction.atomic():
            OrdenTrabajo.objects.create(activo=self.grua, tipo="preventiva")  # Crea un registro de OrdenTrabajo de prueba

    # PRUEBA: comprueba que equipo al umbral aparece en panel de mantenimiento.
    def test_equipo_al_umbral_aparece_en_panel_de_mantenimiento(self):
        # Inicia sesión como 'mantencion'.
        r = self.entrar("mantencion").get(reverse("panel"))
        # Comprueba que self.camioneta esté en list(r.context['alertas'])
        self.assertIn(self.camioneta, list(r.context["alertas"]))
        # Comprueba que la página muestre el texto esperado.
        self.assertContains(r, reverse("crear_ot_preventiva", args=[self.camioneta.pk]))

    # PRUEBA: comprueba que ciclo preventivo completo.
    def test_PR12_ciclo_preventivo_completo(self):
        """Lectura sobre el aviso -> OT preventiva -> cierre -> nueva pauta desde la lectura de cierre."""
        # Inicia sesión como 'mantencion'.
        c = self.entrar("mantencion")
        # Envía (POST) el formulario de la página 'reporte_entrega'
        c.post(reverse("reporte_entrega"), {"activo": self.grua.pk, "valor": 251, "condicion": "operativo",
                                            "uuid_envio": str(uuid.uuid4())})
        # Envía (POST) el formulario de la página 'crear_ot_preventiva'
        c.post(reverse("crear_ot_preventiva", args=[self.grua.pk]), {"costo_estimado": 250000})
        # Pide la página (GET) con el navegador de prueba
        ot = OrdenTrabajo.objects.get(activo=self.grua, tipo="preventiva", estado="abierta")
        # Prepara datos usando datos_ot
        datos = datos_ot(ot, accion="cerrar", trabajos_realizados="Cambio de aceite y filtros 250 h", lectura_al_cierre=253,
                         **{"items-TOTAL_FORMS": 1, "items-0-categoria": "repuestos", "items-0-descripcion": "Kit 250 h",
                            "items-0-proveedor": "Taller", "items-0-cantidad": "1", "items-0-costo_previsto": 245000,
                            "items-0-costo_real": 250000, "items-0-estado": "consumido"})
        c.post(reverse("editar_ot", args=[ot.pk]), datos)  # Envía (POST) el formulario de la página 'editar_ot'
        ot.refresh_from_db()  # Vuelve a leer ot desde la base para ver lo que quedó guardado
        self.grua.refresh_from_db()  # Vuelve a leer self.grua desde la base para ver lo que quedó guardado
        # Comprueba que ot.estado sea igual a 'cerrada'
        self.assertEqual(ot.estado, "cerrada")
        # Comprueba que ot.lectura_al_cierre sea igual a 253
        self.assertEqual(ot.lectura_al_cierre, 253)
        # Comprueba que self.grua.ultima_mantencion_en sea igual a 253
        self.assertEqual(self.grua.ultima_mantencion_en, 253)
        # Comprueba que self.grua.proxima_mantencion sea igual a 503
        self.assertEqual(self.grua.proxima_mantencion, 503)
        # Comprueba que self.grua.estado sea igual a 'disponible'
        self.assertEqual(self.grua.estado, "disponible")
        # Comprueba que sea FALSO: self.grua.requiere_aviso
        self.assertFalse(self.grua.requiere_aviso)


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ20Costos (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se prueba el desglose T1-T5 con números conocidos (T5 = 12 %) y que un costo real faltante deja el
# total 'incompleto' en vez de un número engañoso.
class PruebasRQ20Costos(DatosDemo):
    """Indicador 20 (RQ-20): costos por categoría, T5 = 12 %, costo faltante deja el total incompleto y
    reasignar el equipo no cambia el contrato de la OT."""

    # PRUEBA: comprueba que desglose por categoria con t5 12.
    def test_PR05e_desglose_por_categoria_con_t5_12(self):
        ot = OrdenTrabajo.objects.create(activo=self.grua)  # Crea un registro de OrdenTrabajo de prueba
        # Crea un registro de ItemOT de prueba
        ItemOT.objects.create(orden=ot, categoria="materiales", descripcion="Grasa", costo_real=100000)
        # Crea un registro de ItemOT de prueba
        ItemOT.objects.create(orden=ot, categoria="repuestos", descripcion="Catalina", costo_real=200000)
        # Crea un registro de ItemOT de prueba
        ItemOT.objects.create(orden=ot, categoria="terceros", descripcion="Técnico", costo_real=300000)
        # Crea un registro de ItemOT de prueba
        ItemOT.objects.create(orden=ot, categoria="mano_obra", descripcion="16 HH", costo_real=400000)
        d = ot.costos_por_categoria()  # Prepara d para la prueba
        # Comprueba que [m for _, m in d['filas']] sea igual a [100000, 200000, 300000, 400000, 120000]
        self.assertEqual([m for _, m in d["filas"]], [100000, 200000, 300000, 400000, 120000])
        # Comprueba que d['total'] sea igual a 1120000
        self.assertEqual(d["total"], 1120000)

    # PRUEBA: comprueba que costo faltante deja total incompleto no en cero.
    def test_costo_faltante_deja_total_incompleto_no_en_cero(self):
        d = self.ot_gr01.costos_por_categoria()  # Prepara d para la prueba
        # Comprueba que no haya valor (None).
        self.assertIsNone(d["total"])
        # Comprueba que d['pendientes'] sea igual a 1
        self.assertEqual(d["pendientes"], 1)
        # Inicia sesión como 'mantencion'.
        r = self.entrar("mantencion").get(reverse("editar_ot", args=[self.ot_gr01.pk]))
        # Comprueba que la página MUESTRE "Incompleto".
        self.assertContains(r, "Incompleto")
        # Comprueba que la página MUESTRE "faltan 1 costo(s) real(es)".
        self.assertContains(r, "faltan 1 costo(s) real(es)")

    # PRUEBA: comprueba que bodega registra costo real por categoria.
    def test_bodega_registra_costo_real_por_categoria(self):
        ot = self.ot_gr01  # Prepara ot para la prueba
        datos = datos_ot(ot, accion="guardar")  # Prepara datos usando datos_ot
        # Prepara pendiente para la prueba
        pendiente = [k for k, v in datos.items() if k.endswith("costo_real") and v == ""][0]
        datos[pendiente] = 61000  # Pone costo real al ítem que faltaba
        # Inicia sesión como 'bodega'.
        r = self.entrar("bodega").post(reverse("editar_ot", args=[ot.pk]), datos, follow=True)
        # Comprueba que la página MUESTRE "se guardaron correctamente".
        self.assertContains(r, "se guardaron correctamente")
        # Comprueba que ot.costos_por_categoria()['total'] sea igual a round((128500 + 61000) * 1.12)
        self.assertEqual(ot.costos_por_categoria()["total"], round((128500 + 61000) * 1.12))

    # PRUEBA: comprueba que reasignar equipo no cambia contrato de la ot.
    def test_reasignar_equipo_no_cambia_contrato_de_la_ot(self):
        # Ejecuta la regla de negocio servicios.abrir_ot
        ot = servicios.abrir_ot(self.camioneta, self.admin, tipo="correctiva", diagnostico="Prueba")
        # Comprueba que ot.contrato sea igual a self.norte
        self.assertEqual(ot.contrato, self.norte)
        # Cambia datos de Asignacion directo en la base para preparar el caso
        Asignacion.objects.filter(activo=self.camioneta).update(estado="suspendida")
        # Crea un registro de Asignacion de prueba
        Asignacion.objects.create(activo=self.camioneta, contrato=self.sur, desde=HOY(), hasta=HOY() + timedelta(days=5),
                                  creada_por=self.admin)
        servicios.sincronizar_contrato(self.camioneta)  # Ejecuta la regla de negocio servicios.sincronizar_contrato
        self.camioneta.refresh_from_db()  # Vuelve a leer self.camioneta desde la base para ver lo que quedó guardado
        ot.refresh_from_db()  # Vuelve a leer ot desde la base para ver lo que quedó guardado
        # Comprueba que self.camioneta.contrato sea igual a self.sur
        self.assertEqual(self.camioneta.contrato, self.sur)
        # Comprueba que ot.contrato sea igual a self.norte
        self.assertEqual(ot.contrato, self.norte)
        # Inicia sesión como 'admin'.
        r = self.entrar("admin").get(reverse("panel"))
        # Comprueba que 'FAENA NORTE' esté en [c['orden__contrato__denominacion'] for c in r.context['por_contrato']]
        self.assertIn("FAENA NORTE", [c["orden__contrato__denominacion"] for c in r.context["por_contrato"]])


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ21Cierre (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se prueban todas las reglas del cierre: solo Mantenimiento cierra, la regla del 15 % exige aprobación
# y los datos obligatorios del cierre.
class PruebasRQ21Cierre(DatosDemo):
    """Indicador 21 (RQ-21): bodega no cierra; más de 15 % sobre lo estimado no se cierra sin aprobación de
    administración con motivo, y queda el historial."""

    # ¿POR QUÉ ASÍ? Ayudante que envía el formulario de la OT con el botón 'Validar y cerrar'.
    def cerrar(self, usuario, ot, **kw):  # Ayudante cerrar: prepara datos o pasos que se repiten
        datos = {"accion": "cerrar", "lectura_al_cierre": 500, **kw}  # Prepara datos para la prueba
        # Devuelve el resultado al que llamó
        return self.entrar(usuario).post(reverse("editar_ot", args=[ot.pk]), datos_ot(ot, **datos), follow=True)

    # PRUEBA: comprueba que bodega no puede cerrar.
    def test_PR08f_bodega_no_puede_cerrar(self):
        ot = self.ot_gr01  # Prepara ot para la prueba
        ot.items.filter(costo_real__isnull=True).update(costo_real=58000)  # Completa los costos reales de los ítems
        # Inicia sesión como 'bodega'.
        c = self.entrar("bodega")
        # Comprueba que la página NO muestre ese texto.
        self.assertNotContains(c.get(reverse("editar_ot", args=[ot.pk])), "Validar y cerrar OT")
        # Envía (POST) el formulario de la página 'editar_ot'
        r = c.post(reverse("editar_ot", args=[ot.pk]), datos_ot(ot, accion="cerrar", lectura_al_cierre=500))
        # Comprueba que el servidor responda 403 (acceso denegado).
        self.assertEqual(r.status_code, 403)
        ot.refresh_from_db()  # Vuelve a leer ot desde la base para ver lo que quedó guardado
        # Comprueba que ot.estado sea igual a 'ejecucion'
        self.assertEqual(ot.estado, "ejecucion")
        # Comprueba que el registro SÍ exista en la base de datos.
        self.assertTrue(RegistroAuditoria.objects.filter(operacion="Intento de cierre denegado").exists())

    # PRUEBA: comprueba que administracion tampoco cierra.
    def test_administracion_tampoco_cierra(self):
        ot = self.ot_gr01  # Prepara ot para la prueba
        ot.items.filter(costo_real__isnull=True).update(costo_real=58000)  # Completa los costos reales
        # Comprueba que el valor obtenido sea igual al esperado.
        self.assertEqual(self.entrar("admin").post(reverse("editar_ot", args=[ot.pk]),
                                                   datos_ot(ot, accion="cerrar", lectura_al_cierre=500)).status_code, 403)

    # PRUEBA: comprueba que cierre exige costos reales lectura y trabajos.
    def test_PR08d_cierre_exige_costos_reales_lectura_y_trabajos(self):
        # Usa el ayudante cerrar de esta clase de pruebas
        r = self.cerrar("mantencion", self.ot_gr01, lectura_al_cierre="", trabajos_realizados="")
        # Comprueba que la página MUESTRE "deben tener costo real".
        self.assertContains(r, "deben tener costo real")
        # Comprueba que la página MUESTRE "Ingrese la lectura del equipo al cierre".
        self.assertContains(r, "Ingrese la lectura del equipo al cierre")
        # Comprueba que la página MUESTRE "Registre los trabajos realizados".
        self.assertContains(r, "Registre los trabajos realizados")
        self.ot_gr01.refresh_from_db()  # Vuelve a leer self.ot_gr01 desde la base para ver lo que quedó guardado
        # Comprueba que self.ot_gr01.estado sea igual a 'ejecucion'
        self.assertEqual(self.ot_gr01.estado, "ejecucion")

    # PRUEBA: comprueba que lectura de cierre no puede ser menor a la vigente.
    def test_lectura_de_cierre_no_puede_ser_menor_a_la_vigente(self):
        self.ot_gr01.items.filter(costo_real__isnull=True).update(costo_real=58000)  # Completa los costos reales
        r = self.cerrar("mantencion", self.ot_gr01, lectura_al_cierre=100)  # Usa el ayudante cerrar de esta clase de pruebas
        # Comprueba que la página MUESTRE "No puede ser menor que la lectura vigente".
        self.assertContains(r, "No puede ser menor que la lectura vigente")

    # PRUEBA: comprueba que mantenimiento cierra dentro del margen.
    def test_PR08e_mantenimiento_cierra_dentro_del_margen(self):
        ot = self.ot_gr01  # Prepara ot para la prueba
        ot.items.filter(costo_real__isnull=True).update(costo_real=58000)   # total 208.880 <= 230.000 (estimado + 15 %)
        r = self.cerrar("mantencion", ot)  # Usa el ayudante cerrar de esta clase de pruebas
        # Comprueba que la página MUESTRE "se cerró correctamente".
        self.assertContains(r, "se cerró correctamente")
        ot.refresh_from_db()  # Vuelve a leer ot desde la base para ver lo que quedó guardado
        # Comprueba que (ot.estado, ot.lectura_al_cierre) sea igual a ('cerrada', 500)
        self.assertEqual((ot.estado, ot.lectura_al_cierre), ("cerrada", 500))
        # Comprueba que ot.activo.estado sea igual a 'disponible'
        self.assertEqual(ot.activo.estado, "disponible")

    # PRUEBA: comprueba que sobre 15 por ciento requiere aprobacion con motivo e historial.
    def test_sobre_15_por_ciento_requiere_aprobacion_con_motivo_e_historial(self):
        ot = self.ot_gr01  # Prepara ot para la prueba
        ot.items.filter(costo_real__isnull=True).update(costo_real=80000)   # total 233.520 > 230.000
        r = self.cerrar("mantencion", ot)  # Usa el ayudante cerrar de esta clase de pruebas
        # Comprueba que la página MUESTRE "supera en más de 15 %".
        self.assertContains(r, "supera en más de 15 %")
        ot.refresh_from_db()  # Vuelve a leer ot desde la base para ver lo que quedó guardado
        # Comprueba que ot.estado sea igual a 'ejecucion'
        self.assertEqual(ot.estado, "ejecucion")
        # Pide la página (GET) con el navegador de prueba
        aprobacion = AprobacionCosto.objects.get(orden=ot, estado="pendiente")
        # Comprueba que (aprobacion.monto_estimado, aprobacion.monto_real) sea igual a (200000, 233520)
        self.assertEqual((aprobacion.monto_estimado, aprobacion.monto_real), (200000, 233520))
        # Comprueba que el registro SÍ exista en la base de datos.
        self.assertTrue(Aviso.objects.filter(evento=5, usuario__username="admin").exists())
        # Segundo intento sin aprobación: sigue sin cerrarse ni duplica la solicitud
        self.cerrar("mantencion", ot)
        # Comprueba que AprobacionCosto.objects.filter(orden=ot).count() sea igual a 1
        self.assertEqual(AprobacionCosto.objects.filter(orden=ot).count(), 1)
        # Mantenimiento no puede aprobar; administración sí, y exige motivo
        # Comprueba que el valor obtenido sea igual al esperado.
        self.assertEqual(self.entrar("mantencion").get(reverse("aprobar_costo", args=[aprobacion.pk])).status_code, 403)
        # Inicia sesión como 'admin'.
        admin = self.entrar("admin")
        # Envía (POST) el formulario de la página 'aprobar_costo'
        r = admin.post(reverse("aprobar_costo", args=[aprobacion.pk]), {"decision": "aprobada", "motivo": ""})
        # Comprueba que la página MUESTRE "Escriba el motivo".
        self.assertContains(r, "Escriba el motivo")
        # Envía (POST) el formulario de la página 'aprobar_costo'
        admin.post(reverse("aprobar_costo", args=[aprobacion.pk]), {"decision": "aprobada", "motivo": "Repuesto subió de precio"})
        aprobacion.refresh_from_db()  # Vuelve a leer aprobacion desde la base para ver lo que quedó guardado
        # Comprueba que (aprobacion.estado, aprobacion.resuelta_por.username) sea igual a ('aprobada', 'admin')
        self.assertEqual((aprobacion.estado, aprobacion.resuelta_por.username), ("aprobada", "admin"))
        r = self.cerrar("mantencion", ot)  # Usa el ayudante cerrar de esta clase de pruebas
        # Comprueba que la página MUESTRE "se cerró correctamente".
        self.assertContains(r, "se cerró correctamente")
        # Inicia sesión como 'mantencion'.
        r = self.entrar("mantencion").get(reverse("editar_ot", args=[ot.pk]))
        # Comprueba que la página MUESTRE "Repuesto subió de precio".
        self.assertContains(r, "Repuesto subió de precio")      # el historial queda visible en la OT cerrada

    # PRUEBA: comprueba que aprobacion observada no permite cerrar.
    def test_aprobacion_observada_no_permite_cerrar(self):
        ot = self.ot_gr01  # Prepara ot para la prueba
        ot.items.filter(costo_real__isnull=True).update(costo_real=80000)  # Costos reales altos (para superar el 15 %)
        self.cerrar("mantencion", ot)  # Usa el ayudante cerrar de esta clase de pruebas
        aprobacion = AprobacionCosto.objects.get(orden=ot)  # Pide la página (GET) con el navegador de prueba
        # Como 'admin', envía el formulario de la página 'aprobar_costo'
        self.entrar("admin").post(reverse("aprobar_costo", args=[aprobacion.pk]), {"decision": "observada", "motivo": "Falta cotización"})
        self.cerrar("mantencion", ot)  # Usa el ayudante cerrar de esta clase de pruebas
        ot.refresh_from_db()  # Vuelve a leer ot desde la base para ver lo que quedó guardado
        # Comprueba que ot.estado sea igual a 'ejecucion'
        self.assertEqual(ot.estado, "ejecucion")

    # PRUEBA: comprueba que ot cerrada queda en solo lectura.
    def test_PR08g_ot_cerrada_queda_en_solo_lectura(self):
        cerrada = OrdenTrabajo.objects.filter(estado="cerrada").first()  # Consulta registros de OrdenTrabajo
        # Inicia sesión como 'mantencion'.
        r = self.entrar("mantencion").post(reverse("editar_ot", args=[cerrada.pk]), {"diagnostico": "cambiado", "accion": "guardar"})
        # Comprueba que la página MUESTRE "modo solo lectura".
        self.assertContains(r, "modo solo lectura")
        cerrada.refresh_from_db()  # Vuelve a leer cerrada desde la base para ver lo que quedó guardado
        # Comprueba que los valores sean distintos.
        self.assertNotEqual(cerrada.diagnostico, "cambiado")


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ22OperadorSinCostos (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se revisa la RESPUESTA del servidor (HTML y JSON), no solo lo que se ve: el operador no debe recibir
# costos aunque estén ocultos con CSS.
class PruebasRQ22OperadorSinCostos(DatosDemo):
    """Indicador 22 (RQ-22): la respuesta del servidor al operador no trae costos de OT ni de ítems."""

    # Prepara MONTOS para la prueba
    MONTOS = ["128500", "128.500", "245000", "245.000", "200000", "200.000", "costo", "Costo real", "T5 Costo"]

    # PRUEBA: comprueba que respuestas html sin costos.
    def test_respuestas_html_sin_costos(self):
        # Inicia sesión como 'operador'.
        c = self.entrar("operador")
        # Repite la comprobación para cada url
        for url in [reverse("panel"), reverse("lista_activos"), reverse("hoja_vida", args=[self.ot_gr01.activo.pk]),
                    reverse("hoja_vida", args=[self.ot_gr01.activo.pk]) + "?tab=costos",
                    reverse("hoja_vida", args=[self.grua.pk]) + "?tab=mantenciones"]:
            html = c.get(url).content.decode()  # Pide la página (GET) con el navegador de prueba
            for monto in self.MONTOS + ["$"]:  # Repite la comprobación para cada monto
                # Comprueba que monto NO esté en html
                self.assertNotIn(monto, html, f"{url} contiene «{monto}»")

    # PRUEBA: comprueba que respuesta json sin costos.
    def test_respuesta_json_sin_costos(self):
        # Inicia sesión como 'operador'.
        c = self.entrar("operador")
        datos = c.get(reverse("api_activo", args=[self.grua.pk])).json()  # Abre (GET) la página 'api_activo'
        # Comprueba que sea VERDADERO: datos['ordenes']
        self.assertTrue(datos["ordenes"])
        texto = str(datos)  # Prepara texto usando str
        for clave in ["costo", "items", "245000"]:  # Repite la comprobación para cada clave
            # Comprueba que clave NO esté en texto
            self.assertNotIn(clave, texto)
        # Comprueba que c.get(reverse('api_ot', args=[self.ot_gr01.pk])).status_code sea igual a 403
        self.assertEqual(c.get(reverse("api_ot", args=[self.ot_gr01.pk])).status_code, 403)
        # Comprueba que 'costo' NO esté en str(c.get(reverse('api_activos')).json())
        self.assertNotIn("costo", str(c.get(reverse("api_activos")).json()))

    # PRUEBA: comprueba que mantenimiento si recibe costos.
    def test_mantenimiento_si_recibe_costos(self):
        # Inicia sesión como 'mantencion'.
        datos = self.entrar("mantencion").get(reverse("api_ot", args=[self.ot_gr01.pk])).json()
        # Comprueba que 'costo_total' esté en datos
        self.assertIn("costo_total", datos)
        # Comprueba que sea VERDADERO: datos['costo_incompleto']
        self.assertTrue(datos["costo_incompleto"])

    # PRUEBA: comprueba que operador ve estado de sus equipos.
    def test_operador_ve_estado_de_sus_equipos(self):
        # Inicia sesión como 'operador'.
        r = self.entrar("operador").get(reverse("panel"))
        # Comprueba que la página MUESTRE "GR-01".
        self.assertContains(r, "GR-01")
        # Comprueba que la página MUESTRE "En mantención".
        self.assertContains(r, "En mantención")


# ===========================================================================
# F · Notificaciones por correo
# ===========================================================================
# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ23Correos (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se prueban los 8 eventos de aviso con la bandeja falsa de Django (mail.outbox): no se envían correos
# reales durante las pruebas.
class PruebasRQ23Correos(DatosDemo):
    """Indicador 23 (RQ-23): los ocho eventos generan su correo (texto y HTML, remitente del proyecto)."""

    # ¿POR QUÉ ASÍ? Devuelve los asuntos de los correos enviados para comparar fácilmente qué avisos salieron.
    def asuntos(self):  # Ayudante asuntos: prepara datos o pasos que se repiten
        return [m.subject for m in mail.outbox]  # Devuelve el resultado al que llamó

    # PRUEBA: comprueba que ocho eventos generan correo.
    def test_ocho_eventos_generan_correo(self):
        # Inicia sesión como 'operador'.
        operador = self.entrar("operador")
        # 1 umbral preventivo y 2 falla: la grúa GR-03 pasa su aviso (200 h) con un reporte con falla
        Activo.objects.filter(pk=self.grua.pk).update(lectura_actual=150)
        # Envía (POST) el formulario de la página 'reporte_entrega'
        operador.post(reverse("reporte_entrega"), {"activo": self.grua.pk, "valor": 205, "condicion": "falla",
                                                   "observaciones": "Fuga hidráulica", "uuid_envio": str(uuid.uuid4())})
        # 3 jornada sin reporte
        servicios.revisar_jornada(datetime.combine(HOY(), datetime.min.time().replace(hour=21), tzinfo=servicios.zona_chile()))
        # 4 asignación nueva
        nueva = self.nuevo_activo(codigo="NV-04")
        # Ejecuta la regla de negocio servicios.crear_asignacion
        servicios.crear_asignacion(nueva, self.norte, HOY(), HOY() + timedelta(days=5), self.admin)
        # 5 costo sobre 15 % y 6 OT cerrada
        ot = self.ot_gr01
        ot.items.filter(costo_real__isnull=True).update(costo_real=80000)  # Costos reales altos (para superar el 15 %)
        # Inicia sesión como 'mantencion'.
        mantencion = self.entrar("mantencion")
        # Envía (POST) el formulario de la página 'editar_ot'
        mantencion.post(reverse("editar_ot", args=[ot.pk]), datos_ot(ot, accion="cerrar", lectura_al_cierre=500))
        aprobacion = AprobacionCosto.objects.get(orden=ot)  # Pide la página (GET) con el navegador de prueba
        # Como 'admin', envía el formulario de la página 'aprobar_costo'
        self.entrar("admin").post(reverse("aprobar_costo", args=[aprobacion.pk]), {"decision": "aprobada", "motivo": "OK"})
        # Envía (POST) el formulario de la página 'editar_ot'
        mantencion.post(reverse("editar_ot", args=[ot.pk]), datos_ot(ot, accion="cerrar", lectura_al_cierre=500))
        # 7 documento por vencer y observado
        servicios.revisar_documentos()
        # Pide la página (GET) con el navegador de prueba
        doc = DocumentoEquipo.objects.get(activo=self.camion_bloqueado, estado="pendiente")
        # Como 'hseq', envía el formulario de la página 'revisar_documento'
        self.entrar("hseq").post(reverse("revisar_documento", args=[doc.pk]), {"decision": "rechazado", "motivo": "Ilegible"})
        # 8 recuperación, cambio de contraseña y cambio de correo
        Client().post(reverse("recuperar"), {"email": "bodega@siga-emse.test"})
        # Inicia sesión como 'bodega'.
        bodega = self.entrar("bodega")
        # Envía (POST) el formulario de la página 'cambiar_clave'
        bodega.post(reverse("cambiar_clave"), {"old_password": CLAVE, "new_password1": "Repuesto-Nuevo-26", "new_password2": "Repuesto-Nuevo-26"})
        # Envía (POST) el formulario de la página 'mi_cuenta'
        bodega.post(reverse("mi_cuenta"), {"email": "bodega.nueva@siga-emse.test"})

        asuntos = " | ".join(self.asuntos())  # Prepara asuntos para la prueba
        # Prepara esperados para la prueba
        esperados = {
            1: "llegó al umbral de aviso preventivo", 2: "Falla reportada en GR-03", 3: "sin reporte de entrega",
            4: "Nueva asignación: NV-04", 5: "supera en más de 15 %", 6: "cerrada (GR-01)",
            7: "Documento por vencer", 8: "Recuperación de contraseña",
        }
        for evento, texto in esperados.items():  # Revisa cada evento con su texto esperado
            # Comprueba que texto esté en asuntos
            self.assertIn(texto, asuntos, f"Evento {evento}")
        # Comprueba que 'Documento rechazado' esté en asuntos
        self.assertIn("Documento rechazado", asuntos)
        # Comprueba que 'Se cambió la contraseña' esté en asuntos
        self.assertIn("Se cambió la contraseña", asuntos)
        # Comprueba que sum(('Se cambió el correo' in a for a in self.asuntos())) sea igual a 2
        self.assertEqual(sum("Se cambió el correo" in a for a in self.asuntos()), 2)   # nueva y anterior
        cambio = [m for m in mail.outbox if "Se cambió el correo" in m.subject]  # Prepara cambio para la prueba
        # Comprueba que el valor obtenido sea igual al esperado.
        self.assertEqual({d for m in cambio for d in m.to}, {"bodega.nueva@siga-emse.test", "bodega@siga-emse.test"})
        for m in mail.outbox:  # Repite la comprobación para cada m
            # Comprueba que 'SIGA EMSE' esté en m.from_email
            self.assertIn("SIGA EMSE", m.from_email)
            # Comprueba que m.attachments sea igual a []
            self.assertEqual(m.attachments, [])
            if "Recuperación" not in m.subject:  # Condición del caso
                # Comprueba que sea VERDADERO: any((tipo_ == 'text/html' for _, tipo_ in m.alternatives))  →  m.subject
                self.assertTrue(any(tipo_ == "text/html" for _, tipo_ in m.alternatives), m.subject)
        # El correo complementa el aviso en la plataforma
        # Comprueba que set(Aviso.objects.values_list('evento', flat=True)) sea igual a {1, 2, 3, 4, 5, 6, 7, 8}
        self.assertEqual(set(Aviso.objects.values_list("evento", flat=True)), {1, 2, 3, 4, 5, 6, 7, 8})

    # PRUEBA: comprueba que contenido minimo del correo de umbral.
    def test_contenido_minimo_del_correo_de_umbral(self):
        # Cambia datos de Activo directo en la base para preparar el caso
        Activo.objects.filter(pk=self.grua.pk).update(lectura_actual=150)
        # Como 'operador', envía el formulario de la página 'reporte_entrega'
        self.entrar("operador").post(reverse("reporte_entrega"), {"activo": self.grua.pk, "valor": 205, "condicion": "operativo",
                                                                  "uuid_envio": str(uuid.uuid4())})
        correo = [m for m in mail.outbox if "umbral" in m.subject][0]  # Prepara correo para la prueba
        # Repite la comprobación para cada texto
        for texto in ["GR-03", "Lectura actual: 205 h", "Umbral de aviso: 200 h", "Próxima mantención: 250 h"]:
            # Comprueba que texto esté en correo.body
            self.assertIn(texto, correo.body)
        # Comprueba que correo.to sea igual a ['mantencion@siga-emse.test']
        self.assertEqual(correo.to, ["mantencion@siga-emse.test"])

    # PRUEBA: comprueba que buzon caido no impide la operacion.
    def test_buzon_caido_no_impide_la_operacion(self):
        # Bloque con contexto (se deshace o cierra al salir)
        with mock.patch("core.notificaciones.EmailMultiAlternatives.send", side_effect=OSError("sin buzón")):
            # Inicia sesión como 'operador'.
            r = self.entrar("operador").post(reverse("reporte_entrega"), {
                "activo": self.grua.pk, "valor": 230, "condicion": "falla", "observaciones": "Ruido",
                "uuid_envio": str(uuid.uuid4())}, follow=True)
        # Comprueba que la página MUESTRE "se registró correctamente".
        self.assertContains(r, "se registró correctamente")
        # Comprueba que el registro SÍ exista en la base de datos.
        self.assertTrue(Aviso.objects.filter(evento=2, correo_enviado=False).exists())


# ======================================================================
# GRUPO DE PRUEBAS: PruebasObserverLecturas (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se prueba el Observer: registrar una lectura emite la señal y el receptor decide el aviso; también se
# conecta un receptor de prueba para comprobar que la señal se emite con los datos correctos.
class PruebasObserverLecturas(DatosDemo):
    """Patrón Observer (CR-002): registrar una lectura emite la señal lectura_registrada y el receptor
    avisa a Mantenimiento una sola vez cuando el equipo cruza su umbral de aviso."""

    # ¿POR QUÉ ASÍ? Ayudante que registra una lectura por la pantalla real del reporte.
    def reportar(self, cliente, valor):  # Ayudante reportar: prepara datos o pasos que se repiten
        # Devuelve el resultado al que llamó
        return cliente.post(reverse("reporte_entrega"), {"activo": self.grua.pk, "valor": valor, "condicion": "operativo",
                                                         "uuid_envio": str(uuid.uuid4())})

    # ¿POR QUÉ ASÍ? Cuenta los avisos de umbral para comprobar que no se duplican.
    def avisos_umbral(self):  # Ayudante avisos_umbral: prepara datos o pasos que se repiten
        return [m for m in mail.outbox if "umbral de aviso" in m.subject]  # Devuelve el resultado al que llamó

    # PRUEBA: comprueba que el reporte emite la senal con la lectura y el equipo.
    def test_el_reporte_emite_la_senal_con_la_lectura_y_el_equipo(self):
        recibidas = []  # Prepara recibidas para la prueba

        def espia(sender, lectura, activo, avisaba_antes, **kwargs):  # Función de apoyo espia
            # Llama a recibidas.append
            recibidas.append((sender, lectura.valor, activo.pk, activo.lectura_actual, avisaba_antes))

        lectura_registrada.connect(espia)  # Llama a lectura_registrada.connect
        self.addCleanup(lectura_registrada.disconnect, espia)  # Usa el ayudante addCleanup de esta clase de pruebas
        # Cambia datos de Activo directo en la base para preparar el caso
        Activo.objects.filter(pk=self.grua.pk).update(lectura_actual=150)
        self.reportar(self.entrar("operador"), 205)  # Usa el ayudante reportar de esta clase de pruebas
        # Comprueba que recibidas sea igual a [(Lectura, 205, self.grua.pk, 205, False)]
        self.assertEqual(recibidas, [(Lectura, 205, self.grua.pk, 205, False)])

    # PRUEBA: comprueba que el receptor avisa una sola vez al cruzar el umbral.
    def test_el_receptor_avisa_una_sola_vez_al_cruzar_el_umbral(self):
        # Cambia datos de Activo directo en la base para preparar el caso
        Activo.objects.filter(pk=self.grua.pk).update(lectura_actual=150)
        # Inicia sesión como 'operador'.
        operador = self.entrar("operador")
        self.reportar(operador, 190)                      # bajo el umbral de 200 h: sin aviso
        # Comprueba que self.avisos_umbral() sea igual a []
        self.assertEqual(self.avisos_umbral(), [])
        self.reportar(operador, 205)                      # cruza el umbral: avisa
        cantidad = len(self.avisos_umbral())  # Prepara cantidad usando len
        # Comprueba un límite numérico (menor/mayor que).
        self.assertGreater(cantidad, 0)
        self.reportar(operador, 210)                      # ya estaba sobre el umbral: no repite
        # Comprueba que len(self.avisos_umbral()) sea igual a cantidad
        self.assertEqual(len(self.avisos_umbral()), cantidad)

    # PRUEBA: comprueba que sin receptor la vista no avisa.
    def test_sin_receptor_la_vista_no_avisa(self):
        """Demuestra el desacoplamiento: si se desconecta el observador, la vista sigue funcionando sin avisar."""
        from .signals import avisar_umbral_al_registrar_lectura  # Herramienta usada por las pruebas
        lectura_registrada.disconnect(avisar_umbral_al_registrar_lectura)  # Llama a lectura_registrada.disconnect
        # Usa el ayudante addCleanup de esta clase de pruebas
        self.addCleanup(lectura_registrada.connect, avisar_umbral_al_registrar_lectura)
        # Cambia datos de Activo directo en la base para preparar el caso
        Activo.objects.filter(pk=self.grua.pk).update(lectura_actual=150)
        # Inicia sesión como 'operador'.
        r = self.reportar(self.entrar("operador"), 205)
        # Comprueba que el servidor responda 302 (redirigió a otra página).
        self.assertEqual(r.status_code, 302)
        # Comprueba que self.avisos_umbral() sea igual a []
        self.assertEqual(self.avisos_umbral(), [])


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRQ24CorreosSinDatosDeMas (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se revisa el CONTENIDO del correo al operador: sin costos, sin adjuntos y con enlaces que exigen
# sesión.
class PruebasRQ24CorreosSinDatosDeMas(DatosDemo):
    """Indicador 24 (RQ-24): el correo de OT cerrada al operador no trae costos; sin adjuntos; enlaces con sesión."""

    # PRUEBA: comprueba que correo ot cerrada al operador sin costos.
    def test_correo_ot_cerrada_al_operador_sin_costos(self):
        ot = self.ot_gr01  # Prepara ot para la prueba
        ot.items.filter(costo_real__isnull=True).update(costo_real=58000)  # Completa los costos reales
        # Como 'mantencion', envía el formulario de la página 'editar_ot'
        self.entrar("mantencion").post(reverse("editar_ot", args=[ot.pk]), datos_ot(ot, accion="cerrar", lectura_al_cierre=500))
        al_operador = [m for m in mail.outbox if "operador@siga-emse.test" in m.to]  # Prepara al_operador para la prueba
        # Comprueba que len(al_operador) sea igual a 1
        self.assertEqual(len(al_operador), 1)
        correo = al_operador[0]  # Prepara correo para la prueba
        contenido = correo.body + "".join(c for c, _ in correo.alternatives)  # Prepara contenido para la prueba
        # Repite la comprobación para cada prohibido
        for prohibido in ["$", "costo", "Costo", "128500", "128.500", "58.000", "208.880", "200.000", "T1", "T5"]:
            # Comprueba que prohibido NO esté en contenido
            self.assertNotIn(prohibido, contenido)
        for requerido in ["GR-01", "Fecha de cierre", "Cerrada"]:  # Repite la comprobación para cada requerido
            # Comprueba que requerido esté en correo.body
            self.assertIn(requerido, correo.body)
        # Comprueba que correo.attachments sea igual a []
        self.assertEqual(correo.attachments, [])
        # Su enlace exige sesión
        enlace = re.search(r"https?://[^/]+(/\S+)", correo.body).group(1)
        # Comprueba que Client().get(enlace).status_code sea igual a 302
        self.assertEqual(Client().get(enlace).status_code, 302)

    # PRUEBA: comprueba que correo de falla no adjunta fotos.
    def test_correo_de_falla_no_adjunta_fotos(self):
        # Como 'operador', envía el formulario de la página 'reporte_entrega'
        self.entrar("operador").post(reverse("reporte_entrega"), {
            "activo": self.camioneta.pk, "valor": 9700, "condicion": "falla", "observaciones": "Golpe en puerta",
            "fotos": [imagen_png()], "uuid_envio": str(uuid.uuid4())})
        correo = [m for m in mail.outbox if "Falla reportada" in m.subject][0]  # Prepara correo para la prueba
        # Comprueba que correo.attachments sea igual a []
        self.assertEqual(correo.attachments, [])
        # Comprueba que '/archivos/' NO esté en correo.body
        self.assertNotIn("/archivos/", correo.body)


# ===========================================================================
# G · Usabilidad
# ===========================================================================
# ======================================================================
# GRUPO DE PRUEBAS: PruebasUsabilidad (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Verificaciones automáticas de usabilidad (textos, estados con ícono, botones) que complementan la
# revisión manual en un teléfono.
class PruebasUsabilidad(DatosDemo):
    """Indicadores 25 a 27 (RN-01 a RN-03): verificaciones automáticas complementarias a la revisión en teléfono."""

    # PRUEBA: comprueba que rn01 reglas de estilo para 360 px y 44 px.
    def test_rn01_reglas_de_estilo_para_360_px_y_44_px(self):
        css = (RAIZ / "core/static/core/style.css").read_text(encoding="utf-8")  # Prepara css para la prueba
        # Comprueba que 'min-height: 44px' esté en css
        self.assertIn("min-height: 44px", css)
        # Comprueba que '@media (max-width: 700px)' esté en css
        self.assertIn("@media (max-width: 700px)", css)
        # Comprueba que '.tabla-scroll { overflow-x: auto; }' esté en css
        self.assertIn(".tabla-scroll { overflow-x: auto; }", css)

    # PRUEBA: comprueba que rn02 errores junto al campo sin codigos internos.
    def test_rn02_errores_junto_al_campo_sin_codigos_internos(self):
        # Inicia sesión como 'operador'.
        r = self.entrar("operador").post(reverse("reporte_entrega"), {"activo": "", "valor": "abc", "condicion": "operativo",
                                                                     "observaciones": "No se pierde"})
        html = r.content.decode()  # Prepara html para la prueba
        # Comprueba que 'Seleccione el equipo que entrega' esté en html
        self.assertIn("Seleccione el equipo que entrega", html)
        # Comprueba que 'Ingrese solo números' esté en html
        self.assertIn("Ingrese solo números", html)
        # Comprueba que 'No se pierde' esté en html
        self.assertIn("No se pierde", html)
        # Repite la comprobación para cada codigo
        for codigo in ["IntegrityError", "Traceback", "invalid_choice", "This field", "None"]:
            # Comprueba que codigo NO esté en html
            self.assertNotIn(codigo, html)

    # PRUEBA: comprueba que rn03 estados con icono y texto.
    def test_rn03_estados_con_icono_y_texto(self):
        # Inicia sesión como 'mantencion'.
        r = self.entrar("mantencion").get(reverse("lista_activos"))
        # Comprueba que la página MUESTRE '<span aria-hidden="true">✓</span> Disponible'.
        self.assertContains(r, '<span aria-hidden="true">✓</span> Disponible')
        # Comprueba que la página MUESTRE '<span aria-hidden="true">⛔</span> Bloqueado por documentación'.
        self.assertContains(r, '<span aria-hidden="true">⛔</span> Bloqueado por documentación')

    # PRUEBA: comprueba que rn03 contraste wcag aa.
    def test_rn03_contraste_wcag_aa(self):
        def luminancia(hexa):  # Función de apoyo luminancia
            # Convierte el color hexadecimal a rojo, verde y azul (0 a 1)
            r, g, b = (int(hexa[i:i + 2], 16) / 255 for i in (1, 3, 5))
            f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # Prepara f para la prueba
            return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)  # Devuelve el resultado al que llamó

        def contraste(a, b):  # Función de apoyo contraste
            la, lb = sorted([luminancia(a), luminancia(b)], reverse=True)  # Prepara la y lb
            return (la + 0.05) / (lb + 0.05)  # Devuelve el resultado al que llamó

        pares = [("#24292e", "#ffffff"), ("#575c61", "#ffffff"), ("#575c61", "#f5f6f7"), ("#575c61", "#e8eef4"),
                 ("#ffffff", "#17324d"), ("#17324d", "#e8eef4"), ("#b42318", "#ffffff"), ("#24292e", "#fff3cd"),
                 ("#24292e", "#fde8e6"), ("#24292e", "#e6f4ec"), ("#24292e", "#e7effa"), ("#575c61", "#e3e5e8")]
        for texto, fondo in pares:  # Revisa el contraste de cada par texto/fondo
            # Comprueba un límite numérico (menor/mayor que).
            self.assertGreaterEqual(contraste(texto, fondo), 4.5, f"{texto} sobre {fondo}")


# ===========================================================================
# H · Seguridad y operación
# ===========================================================================
# ======================================================================
# GRUPO DE PRUEBAS: PruebasRN04Credenciales (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se prueba el hash Argon2 de las contraseñas, el bloqueo por intentos y el cierre de sesión por
# inactividad.
class PruebasRN04Credenciales(DatosDemo):
    """Indicador 28 (RN-04): hash robusto, límite de intentos y cierre por inactividad."""

    # PRUEBA: comprueba que hash argon2id.
    def test_hash_argon2id(self):
        # Comprueba que settings.PASSWORD_HASHERS[0] sea igual a 'django.contrib.auth.hashers.Argon2PasswordHasher'
        self.assertEqual(settings.PASSWORD_HASHERS[0], "django.contrib.auth.hashers.Argon2PasswordHasher")
        # Comprueba que sea VERDADERO: User.objects.get(username='operador').password.startswith('argon2$argon2id$')
        self.assertTrue(User.objects.get(username="operador").password.startswith("argon2$argon2id$"))

    # PRUEBA: comprueba que largo minimo y contrasena comun rechazados.
    def test_largo_minimo_y_contrasena_comun_rechazados(self):
        # Arma el formulario CuentaForm con datos de prueba
        f = CuentaForm({"username": "x1", "first_name": "A", "last_name": "B", "rut": "12.345.678-5", "email": "a@b.cl",
                        "rol": "Bodega", "password1": "password", "password2": "password"})
        # Comprueba que sea FALSO: f.is_valid()
        self.assertFalse(f.is_valid())
        # Comprueba que 'password1' esté en f.errors
        self.assertIn("password1", f.errors)
        # Arma el formulario CuentaForm con datos de prueba
        f = CuentaForm({"username": "x1", "first_name": "A", "last_name": "B", "rut": "12.345.678-5", "email": "a@b.cl",
                        "rol": "Bodega", "password1": "Ab1-", "password2": "Ab1-"})
        # Comprueba que sea FALSO: f.is_valid()
        self.assertFalse(f.is_valid())

    # PRUEBA: comprueba que bloqueo tras cinco intentos.
    def test_PR14c_bloqueo_tras_cinco_intentos(self):
        c = Client()  # Navegador de prueba sin sesión iniciada
        for _ in range(5):  # Repite la comprobación para cada _
            # Envía (POST) el formulario de la página 'login'
            c.post(reverse("login"), {"username": "bodega", "password": "mala"})
        # Envía (POST) el formulario de la página 'login'
        r = c.post(reverse("login"), {"username": "bodega", "password": CLAVE}, follow=True)
        # Comprueba que la página MUESTRE "Cuenta bloqueada temporalmente".
        self.assertContains(r, "Cuenta bloqueada temporalmente")
        # Comprueba que '_auth_user_id' NO esté en c.session
        self.assertNotIn("_auth_user_id", c.session)

    # PRUEBA: comprueba que cierre de sesion por inactividad.
    def test_cierre_de_sesion_por_inactividad(self):
        # Comprueba que sea VERDADERO: settings.SESSION_SAVE_EVERY_REQUEST
        self.assertTrue(settings.SESSION_SAVE_EVERY_REQUEST)
        # Comprueba un límite numérico (menor/mayor que).
        self.assertLessEqual(settings.SESSION_COOKIE_AGE, 30 * 60)
        # Inicia sesión como 'operador'.
        c = self.entrar("operador")
        Session.objects.update(expire_date=timezone.now() + timedelta(seconds=60))  # Simula que la sesión está por vencer
        c.get(reverse("panel"))  # Abre (GET) la página 'panel'
        restante = (Session.objects.get().expire_date - timezone.now()).total_seconds()  # Prepara restante para la prueba
        # Comprueba un límite numérico (menor/mayor que).
        self.assertGreater(restante, settings.SESSION_COOKIE_AGE - 60)            # cada solicitud renueva el plazo
        Session.objects.update(expire_date=timezone.now() - timedelta(seconds=1))  # pasó el plazo sin actividad
        r = c.get(reverse("panel"))  # Abre (GET) la página 'panel'
        # Comprueba que el servidor responda 302 (redirigió a otra página).
        self.assertEqual(r.status_code, 302)
        # Comprueba que reverse('login') esté en r['Location']
        self.assertIn(reverse("login"), r["Location"])


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRN05AutorizacionPorRuta (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Pruebas de 'cambiar el número en la dirección' (IDOR): cada pantalla y cada API se prueban con un
# usuario que NO debería ver ese equipo u OT, y se espera 403 o 404.
class PruebasRN05AutorizacionPorRuta(DatosDemo):
    """Indicador 29 (RN-05): cambiar el identificador en la URL o en la API no da acceso a equipos, OT ni
    archivos de otro contrato. Una prueba por ruta."""

    # Prepara los datos de prueba UNA vez para todo el grupo (equipos, usuarios, contratos...).
    # ¿POR QUÉ ASÍ? Prepara datos AJENOS (foto, OT y documento de CM-02, que es de otro contrato) para intentar
    # abrirlos sin permiso.
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()  # Prepara los datos comunes
        # Crea un registro de Lectura de prueba
        lectura = Lectura.objects.create(activo=cls.camioneta2, valor=24400, autor=User.objects.get(username="admin"))
        # Cambia foto_ajena para preparar el caso
        cls.foto_ajena = FotoLectura.objects.create(lectura=lectura, imagen="reportes/ajena.png")
        # Cambia ot_ajena para preparar el caso
        cls.ot_ajena = OrdenTrabajo.objects.create(activo=cls.camioneta2, tipo="correctiva", diagnostico="ajena")
        # Cambia doc_ajeno para preparar el caso
        cls.doc_ajeno = DocumentoEquipo.objects.filter(activo=cls.camioneta2).first()

    # Se ejecuta ANTES de cada prueba del grupo.
    # ¿POR QUÉ ASÍ? Antes de cada prueba se inicia sesión como el operador de FAENA NORTE, que NO debe ver nada de
    # CM-02 (FAENA SUR).
    def setUp(self):
        super().setUp()  # Preparación normal antes de cada prueba
        # Inicia sesión como 'operador'.
        self.c = self.entrar("operador")     # FAENA NORTE; CM-02 es de FAENA SUR

    # PRUEBA: comprueba que ruta hoja de vida.
    def test_ruta_hoja_de_vida(self):
        # Comprueba que self.c.get(reverse('hoja_vida', args=[self.camioneta2.pk])).status_code sea igual a 404
        self.assertEqual(self.c.get(reverse("hoja_vida", args=[self.camioneta2.pk])).status_code, 404)

    # PRUEBA: comprueba que ruta api equipo.
    def test_ruta_api_equipo(self):
        # Comprueba que self.c.get(reverse('api_activo', args=[self.camioneta2.pk])).status_code sea igual a 404
        self.assertEqual(self.c.get(reverse("api_activo", args=[self.camioneta2.pk])).status_code, 404)

    # PRUEBA: comprueba que ruta api lista de equipos.
    def test_ruta_api_lista_de_equipos(self):
        # Prepara codigos para la prueba
        codigos = {a["codigo"] for a in self.c.get(reverse("api_activos")).json()["activos"]}
        # Comprueba que 'CM-02' NO esté en codigos
        self.assertNotIn("CM-02", codigos)

    # PRUEBA: comprueba que ruta api ot.
    def test_ruta_api_ot(self):
        # Comprueba que self.c.get(reverse('api_ot', args=[self.ot_ajena.pk])).status_code sea igual a 403
        self.assertEqual(self.c.get(reverse("api_ot", args=[self.ot_ajena.pk])).status_code, 403)

    # PRUEBA: comprueba que ruta editar ot.
    def test_ruta_editar_ot(self):
        # Comprueba que self.c.get(reverse('editar_ot', args=[self.ot_ajena.pk])).status_code sea igual a 403
        self.assertEqual(self.c.get(reverse("editar_ot", args=[self.ot_ajena.pk])).status_code, 403)

    # PRUEBA: comprueba que ruta crear ot.
    def test_ruta_crear_ot(self):
        # Comprueba que self.c.post(reverse('crear_ot_preventiva', args=[self.camioneta2.pk])).status_code sea igual a 403
        self.assertEqual(self.c.post(reverse("crear_ot_preventiva", args=[self.camioneta2.pk])).status_code, 403)

    # PRUEBA: comprueba que ruta reporte de entrega.
    def test_ruta_reporte_de_entrega(self):
        # Pide la página (POST) con el navegador de prueba
        r = self.c.post(reverse("reporte_entrega"), {"activo": self.camioneta2.pk, "valor": 25000, "condicion": "operativo",
                                                     "uuid_envio": str(uuid.uuid4())})
        # Comprueba que 'activo' esté en r.context['form'].errors
        self.assertIn("activo", r.context["form"].errors)

    # PRUEBA: comprueba que ruta documentos.
    def test_ruta_documentos(self):
        # Comprueba que self.c.get(reverse('documentos_activo', args=[self.camioneta2.pk])).status_code sea igual a 403
        self.assertEqual(self.c.get(reverse("documentos_activo", args=[self.camioneta2.pk])).status_code, 403)

    # PRUEBA: comprueba que ruta archivo foto de otro contrato.
    def test_ruta_archivo_foto_de_otro_contrato(self):
        # Firma un enlace a archivo (Proxy)
        enlace = firmar(self.foto_ajena.imagen.name, User.objects.get(username="operador"))
        # Comprueba que self.c.get(enlace).status_code sea igual a 403
        self.assertEqual(self.c.get(enlace).status_code, 403)

    # PRUEBA: comprueba que ruta archivo documento.
    def test_ruta_archivo_documento(self):
        # Firma un enlace a archivo (Proxy)
        enlace = firmar(self.doc_ajeno.archivo.name, User.objects.get(username="operador"))
        # Comprueba que self.c.get(enlace).status_code sea igual a 403
        self.assertEqual(self.c.get(enlace).status_code, 403)

    # PRUEBA: comprueba que ruta ruta antigua sin firma.
    def test_ruta_ruta_antigua_sin_firma(self):
        # Comprueba que self.c.get('/archivos/reportes/ajena.png').status_code sea igual a 404
        self.assertEqual(self.c.get("/archivos/reportes/ajena.png").status_code, 404)

    # PRUEBA: comprueba que ruta busqueda.
    def test_ruta_busqueda(self):
        r = self.c.get(reverse("buscar"), {"q": "CM-02"}, follow=True)  # Pide la página (GET) con el navegador de prueba
        # Comprueba que la página MUESTRE "No se encontró ningún equipo".
        self.assertContains(r, "No se encontró ningún equipo")

    # PRUEBA: comprueba que ruta consulta de flota.
    def test_ruta_consulta_de_flota(self):
        # Prepara codigos para la prueba
        codigos = {a.codigo for a in self.c.get(reverse("consulta_flota"), {"estado": ""}).context["resultados"]}
        # Comprueba que 'CM-02' NO esté en codigos
        self.assertNotIn("CM-02", codigos)

    # PRUEBA: comprueba que ruta aprobaciones y usuarios.
    def test_ruta_aprobaciones_y_usuarios(self):
        for nombre in ["usuarios", "usuario_nuevo", "asignaciones", "mensajes"]:  # Repite la comprobación para cada nombre
            # Comprueba que self.c.get(reverse(nombre)).status_code sea igual a 403
            self.assertEqual(self.c.get(reverse(nombre)).status_code, 403, nombre)

    # PRUEBA: comprueba que post sin token csrf rechazado.
    def test_PR16a_post_sin_token_csrf_rechazado(self):
        c = Client(enforce_csrf_checks=True)  # Prepara c usando Client
        c.login(username="operador", password=CLAVE)  # Llama a c.login
        # Envía (POST) el formulario de la página 'reporte_entrega'
        r = c.post(reverse("reporte_entrega"), {"activo": self.camioneta.pk, "valor": 9700, "condicion": "operativo"})
        # Comprueba que el servidor responda 403 (acceso denegado).
        self.assertEqual(r.status_code, 403)

    # PRUEBA: comprueba que busqueda con texto malicioso.
    def test_PR16b_busqueda_con_texto_malicioso(self):
        # Pide la página (GET) con el navegador de prueba
        r = self.c.get(reverse("buscar"), {"q": "' OR 1=1 --"}, follow=True)
        # Comprueba que el servidor responda 200 (la página abrió bien).
        self.assertEqual(r.status_code, 200)
        # Comprueba que la página MUESTRE "No se encontró ningún equipo".
        self.assertContains(r, "No se encontró ningún equipo")

    # PRUEBA: comprueba que busqueda no redirige a un sitio externo.
    def test_busqueda_no_redirige_a_un_sitio_externo(self):
        # Pide la página (GET) con el navegador de prueba
        r = self.c.get(reverse("buscar"), {"q": "no-existe"}, HTTP_REFERER="https://sitio-malicioso.example/robar")
        # Comprueba que el servidor responda 302 (redirigió a otra página).
        self.assertEqual(r.status_code, 302)
        # Comprueba que r['Location'] sea igual a reverse('panel')
        self.assertEqual(r["Location"], reverse("panel"))
        # Pide la página (GET) con el navegador de prueba
        r = self.c.get(reverse("buscar"), {"q": "no-existe"}, HTTP_REFERER="http://testserver" + reverse("lista_activos"))
        # Comprueba que r['Location'] sea igual a 'http://testserver' + reverse('lista_activos')
        self.assertEqual(r["Location"], "http://testserver" + reverse("lista_activos"))

    # PRUEBA: comprueba que texto con script se muestra escapado.
    def test_PR16c_texto_con_script_se_muestra_escapado(self):
        # Pide la página (POST) con el navegador de prueba
        self.c.post(reverse("reporte_entrega"), {"activo": self.camioneta.pk, "valor": 9700, "condicion": "observaciones",
                                                 "observaciones": "<script>alert(1)</script>", "uuid_envio": str(uuid.uuid4())})
        # Inicia sesión como 'mantencion'.
        r = self.entrar("mantencion").get(reverse("hoja_vida", args=[self.camioneta.pk]), {"tab": "lecturas"})
        # Comprueba que la página NO muestre "<script>alert(1)</script>".
        self.assertNotContains(r, "<script>alert(1)</script>")
        # Comprueba que la página MUESTRE "&lt;script&gt;".
        self.assertContains(r, "&lt;script&gt;")

    # PRUEBA: comprueba que sin sesion redirige al login.
    def test_PR14d_sin_sesion_redirige_al_login(self):
        # Repite la comprobación para cada nombre
        for nombre in ["panel", "reporte_entrega", "lista_ordenes", "lista_activos", "consulta_flota", "api_activos"]:
            r = Client().get(reverse(nombre))  # Navegador de prueba sin sesión iniciada
            # Comprueba que r.status_code sea igual a 302
            self.assertEqual(r.status_code, 302, nombre)


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRN06Archivos (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se prueba que los archivos no se abren sin sesión, con enlace vencido, con enlace de otra persona ni
# sin permiso sobre el equipo (Proxy de protección).
@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class PruebasRN06Archivos(DatosDemo):
    """Indicador 30 (RN-06): fotos y documentos fuera de la carpeta pública; no se abren sin sesión ni desde
    otra cuenta; el enlace vence."""

    # ¿POR QUÉ ASÍ? Ayudante que sube una foto mediante un reporte real para tener un archivo privado que intentar
    # abrir.
    def subir_foto(self):  # Ayudante subir_foto: prepara datos o pasos que se repiten
        # Como 'operador', envía el formulario de la página 'reporte_entrega'
        self.entrar("operador").post(reverse("reporte_entrega"), {
            "activo": self.camioneta.pk, "valor": 9800, "condicion": "observaciones",
            "observaciones": "Rayón puerta", "fotos": [imagen_png("puerta.png")], "uuid_envio": str(uuid.uuid4()),
        })
        return FotoLectura.objects.get(lectura__valor=9800)  # Devuelve el resultado al que llamó

    # PRUEBA: comprueba que guardada fuera de la carpeta publica.
    def test_guardada_fuera_de_la_carpeta_publica(self):
        foto = self.subir_foto()  # Usa el ayudante subir_foto de esta clase de pruebas
        # Comprueba que sea VERDADERO: Path(foto.imagen.path).is_relative_to(Path(settings.MEDIA_ROOT))
        self.assertTrue(Path(foto.imagen.path).is_relative_to(Path(settings.MEDIA_ROOT)))
        # Comprueba que sea FALSO: str(settings.MEDIA_ROOT).startswith(str(RAIZ / 'core' / 'static'))
        self.assertFalse(str(settings.MEDIA_ROOT).startswith(str(RAIZ / "core" / "static")))
        # Comprueba que Client().get(settings.MEDIA_URL + foto.imagen.name).status_code sea igual a 404
        self.assertEqual(Client().get(settings.MEDIA_URL + foto.imagen.name).status_code, 404)

    # PRUEBA: comprueba que se abre con sesion y enlace propio.
    def test_se_abre_con_sesion_y_enlace_propio(self):
        foto = self.subir_foto()  # Usa el ayudante subir_foto de esta clase de pruebas
        # Inicia sesión como 'mantencion'.
        c = self.entrar("mantencion")
        # Pide la página (GET) con el navegador de prueba
        r = c.get(firmar(foto.imagen.name, User.objects.get(username="mantencion")))
        # Comprueba que el servidor responda 200 (la página abrió bien).
        self.assertEqual(r.status_code, 200)
        # Comprueba que r['Content-Type'] sea igual a 'image/png'
        self.assertEqual(r["Content-Type"], "image/png")
        # Comprueba que sea VERDADERO: b''.join(r.streaming_content).startswith(b'\x89PNG')
        self.assertTrue(b"".join(r.streaming_content).startswith(b"\x89PNG"))

    # PRUEBA: comprueba que sin sesion no se abre.
    def test_sin_sesion_no_se_abre(self):
        foto = self.subir_foto()  # Usa el ayudante subir_foto de esta clase de pruebas
        enlace = firmar(foto.imagen.name, User.objects.get(username="mantencion"))  # Firma un enlace a archivo (Proxy)
        # Comprueba que Client().get(enlace).status_code sea igual a 302
        self.assertEqual(Client().get(enlace).status_code, 302)

    # PRUEBA: comprueba que desde otra cuenta no se abre.
    def test_desde_otra_cuenta_no_se_abre(self):
        foto = self.subir_foto()  # Usa el ayudante subir_foto de esta clase de pruebas
        enlace = firmar(foto.imagen.name, User.objects.get(username="mantencion"))  # Firma un enlace a archivo (Proxy)
        # Comprueba que self.entrar('admin').get(enlace).status_code sea igual a 403
        self.assertEqual(self.entrar("admin").get(enlace).status_code, 403)

    # PRUEBA: comprueba que cuenta sin permiso no se abre.
    def test_cuenta_sin_permiso_no_se_abre(self):
        foto = self.subir_foto()  # Usa el ayudante subir_foto de esta clase de pruebas
        # Comprueba que el valor obtenido sea igual al esperado.
        self.assertEqual(self.entrar("bodega").get(firmar(foto.imagen.name, User.objects.get(username="bodega"))).status_code, 403)

    # PRUEBA: comprueba que el enlace vence.
    def test_el_enlace_vence(self):
        foto = self.subir_foto()  # Usa el ayudante subir_foto de esta clase de pruebas
        enlace = firmar(foto.imagen.name, User.objects.get(username="mantencion"))  # Firma un enlace a archivo (Proxy)
        # Inicia sesión como 'mantencion'.
        c = self.entrar("mantencion")
        # Bloque con contexto (se deshace o cierra al salir)
        with mock.patch("django.core.signing.time.time", return_value=time.time() + settings.ARCHIVO_ENLACE_SEGUNDOS + 5):
            r = c.get(enlace)  # Pide la página (GET) con el navegador de prueba
        # Comprueba que el servidor responda 410 (enlace vencido).
        self.assertEqual(r.status_code, 410)
        # Comprueba que la página MUESTRE "venció".
        self.assertContains(r, "venció", status_code=410)

    # PRUEBA: comprueba que documento del equipo solo para roles autorizados.
    def test_documento_del_equipo_solo_para_roles_autorizados(self):
        doc = DocumentoEquipo.objects.filter(activo=self.camioneta).first()  # Consulta registros de DocumentoEquipo
        # Revisa qué roles entran (200) y cuáles no (403)
        for usuario, esperado in [("hseq", 200), ("admin", 200), ("mantencion", 200), ("operador", 403), ("bodega", 403)]:
            u = User.objects.get(username=usuario)  # Pide la página (GET) con el navegador de prueba
            # Comprueba que self.entrar(usuario).get(firmar(doc.archivo.name, u)).status_code sea igual a esperado
            self.assertEqual(self.entrar(usuario).get(firmar(doc.archivo.name, u)).status_code, esperado, usuario)

    # PRUEBA: comprueba que ruta con punto punto bloqueada.
    def test_PR17f_ruta_con_punto_punto_bloqueada(self):
        enlace = firmar("reportes/../../db.sqlite3", User.objects.get(username="admin"))  # Firma un enlace a archivo (Proxy)
        # Comprueba que self.entrar('admin').get(enlace).status_code esté en (403, 404)
        self.assertIn(self.entrar("admin").get(enlace).status_code, (403, 404))

    # PRUEBA: comprueba que evidencia de ot.
    def test_PR17g_evidencia_de_ot(self):
        # Inicia sesión como 'mantencion'.
        c = self.entrar("mantencion")
        ot = self.ot_gr01  # Prepara ot para la prueba
        # Envía (POST) el formulario de la página 'editar_ot'
        c.post(reverse("editar_ot", args=[ot.pk]), datos_ot(ot, evidencias=[imagen_png("ev.png")], accion="guardar"))
        ev = EvidenciaOT.objects.get(orden=ot)  # Pide la página (GET) con el navegador de prueba
        # Comprueba que c.get(firmar(ev.imagen.name, User.objects.get(username='mantencion'))).status_code sea igual a 200
        self.assertEqual(c.get(firmar(ev.imagen.name, User.objects.get(username="mantencion"))).status_code, 200)
        # Comprueba que el valor obtenido sea igual al esperado.
        self.assertEqual(self.entrar("operador").get(firmar(ev.imagen.name, User.objects.get(username="operador"))).status_code, 403)


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRN07yRN08Repositorio (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se lee el archivo del flujo de GitHub Actions y .gitignore para comprobar que las pruebas corren en
# cada push y que los secretos (.env, base de datos) no se suben al repositorio.
class PruebasRN07yRN08Repositorio(TestCase):
    """Indicadores 31 y 32 (RN-07, RN-08): la suite corre en cada push; configuración y secretos fuera del repositorio."""

    # PRUEBA: comprueba que flujo de integracion continua.
    def test_flujo_de_integracion_continua(self):
        flujo = (RAIZ / ".github/workflows/pruebas.yml").read_text(encoding="utf-8")  # Prepara flujo para la prueba
        # Comprueba que 'push' esté en flujo
        self.assertIn("push", flujo)
        # Comprueba que 'manage.py test core' esté en flujo
        self.assertIn("manage.py test core", flujo)

    # PRUEBA: comprueba que secretos fuera del codigo.
    def test_secretos_fuera_del_codigo(self):
        ajustes = (RAIZ / "emse/settings.py").read_text(encoding="utf-8")  # Prepara ajustes para la prueba
        # Comprueba que el texto NO tenga ese patrón.
        self.assertNotRegex(ajustes, r"SECRET_KEY\s*=\s*['\"]")
        # Comprueba que "EMAIL_HOST_PASSWORD = '" NO esté en ajustes
        self.assertNotIn("EMAIL_HOST_PASSWORD = '", ajustes)
        ignorados = (RAIZ / ".gitignore").read_text(encoding="utf-8")  # Prepara ignorados para la prueba
        for patron in [".env", "db.sqlite3", "media/"]:  # Repite la comprobación para cada patron
            # Comprueba que patron esté en ignorados
            self.assertIn(patron, ignorados)
        ejemplo = (RAIZ / ".env.example").read_text(encoding="utf-8")  # Prepara ejemplo para la prueba
        # Comprueba que 'DJANGO_SECRET_KEY=' esté en ejemplo
        self.assertIn("DJANGO_SECRET_KEY=", ejemplo)
        # Comprueba que el texto NO tenga ese patrón.
        self.assertNotRegex(ejemplo, r"DJANGO_SECRET_KEY=\S{20,}")


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRN09Rendimiento (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Prueba de rendimiento dentro de la suite: se cargan 100 equipos, 10.000 lecturas y 1.000 OT con
# bulk_create (una inserción masiva, mucho más rápida que crear de a uno) y se mide el p95.
class PruebasRN09Rendimiento(TestCase):
    """Indicador 33 (RN-09): panel de mantenimiento y búsqueda en 2 s o menos en el 95 % de las consultas,
    con 100 equipos, 10.000 lecturas y 1.000 OT cargados."""

    # Prepara los datos de prueba UNA vez para todo el grupo (equipos, usuarios, contratos...).
    # ¿POR QUÉ ASÍ? bulk_create para cargar miles de registros en segundos; los datos se crean UNA vez para la clase.
    @classmethod
    def setUpTestData(cls):
        crear_roles()  # Crea los roles
        tipos, docs = crear_tipos()  # Prepara tipos y docs
        cls.usuario = User.objects.create_user("mant_carga", password=CLAVE)  # Cambia usuario para preparar el caso
        cls.usuario.groups.add(Group.objects.get(name="Mantenimiento"))  # Le da el rol Mantenimiento
        contrato = Contrato.objects.create(numero="CT-C", denominacion="CARGA")  # Crea un registro de Contrato de prueba
        tipo_ = tipos["Grúa horquilla"]  # Prepara tipo_ para la prueba
        # Prepara activos para la prueba
        activos = Activo.objects.bulk_create([
            Activo(codigo=f"C-{i:03d}", nombre="Grúa", tipo=tipo_, unidad="h", intervalo=250, umbral_aviso=200,
                   lectura_actual=150 + i, contrato=contrato) for i in range(100)])
        izaje = docs["Certificación de izaje"]  # Prepara izaje para la prueba
        # Crea muchos documentos de una vez (prueba de carga)
        DocumentoEquipo.objects.bulk_create([
            DocumentoEquipo(activo=a, tipo=izaje, archivo="documentos/c.pdf", estado="aprobado", subido_por=cls.usuario,
                            fecha_emision=date(2026, 1, 1), fecha_vencimiento=date(2027, 12, 31)) for a in activos])
        ahora = timezone.now()  # Prepara ahora para la prueba
        # Crea muchas lecturas de una vez
        Lectura.objects.bulk_create([
            Lectura(activo=activos[i % 100], valor=100 + i // 100, autor=cls.usuario, fecha=ahora - timedelta(hours=i),
                    condicion="observaciones" if i % 50 == 0 else "operativo") for i in range(10000)])
        # Prepara ots para la prueba
        ots = OrdenTrabajo.objects.bulk_create([
            OrdenTrabajo(activo=activos[i % 100], tipo="correctiva", estado="cerrada", contrato=contrato,
                         responsable=cls.usuario) for i in range(1000)])
        ItemOT.objects.bulk_create([ItemOT(orden=o, descripcion="Ítem", costo_real=1000) for o in ots])  # Un ítem por OT

    # ¿POR QUÉ ASÍ? Mide n veces y calcula el percentil 95 (no el promedio), que es lo que exige RN-09.
    def medir(self, c, url, datos=None, n=20):  # Ayudante medir: prepara datos o pasos que se repiten
        tiempos = []  # Prepara tiempos para la prueba
        for _ in range(n):  # Repite la comprobación para cada _
            t = time.perf_counter()  # Prepara t para la prueba
            r = c.get(url, datos or {})  # Pide la página (GET) con el navegador de prueba
            tiempos.append(time.perf_counter() - t)  # Llama a tiempos.append
            # Comprueba que r.status_code esté en (200, 302)
            self.assertIn(r.status_code, (200, 302))
        tiempos.sort()  # Llama a tiempos.sort
        return tiempos[int(0.95 * n) - 1]  # Devuelve el resultado al que llamó

    # PRUEBA: comprueba que volumen y tiempos.
    def test_volumen_y_tiempos(self):
        # Comprueba que el valor obtenido sea igual al esperado.
        self.assertEqual((Activo.objects.count(), Lectura.objects.count(), OrdenTrabajo.objects.count()), (100, 10000, 1000))
        c = Client()  # Navegador de prueba sin sesión iniciada
        c.force_login(self.usuario)  # Llama a c.force_login
        p95_panel = self.medir(c, reverse("panel"))  # Usa el ayudante medir de esta clase de pruebas
        # Usa el ayudante medir de esta clase de pruebas
        p95_busqueda = self.medir(c, reverse("consulta_flota"), {"estado": "disponible"})
        # Usa el ayudante medir de esta clase de pruebas
        p95_disponibilidad = self.medir(c, reverse("consulta_flota"),
                                        {"desde": "2027-01-10", "hasta": "2027-01-20"}, n=10)
        p95_rapida = self.medir(c, reverse("buscar"), {"q": "C-050"})  # Usa el ayudante medir de esta clase de pruebas
        # Revisa el tiempo de respuesta (percentil 95) de cada página
        for nombre, p95 in [("panel", p95_panel), ("búsqueda", p95_busqueda),
                            ("disponibilidad", p95_disponibilidad), ("búsqueda rápida", p95_rapida)]:
            # Comprueba un límite numérico (menor/mayor que).
            self.assertLessEqual(p95, 2.0, f"p95 de {nombre}: {p95:.2f} s")


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRN10HoraDeChile (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se prueban fechas de cambio de horario de Chile: una regla escrita con '-3' fijo fallaría esos días.
class PruebasRN10HoraDeChile(DatosDemo):
    """Indicador 34 (RN-10): hora de corte, plazos y vencimientos en hora de Chile, incluido el cambio de horario."""

    # PRUEBA: comprueba que zona horaria.
    def test_zona_horaria(self):
        # Comprueba que settings.TIME_ZONE sea igual a 'America/Santiago'
        self.assertEqual(settings.TIME_ZONE, "America/Santiago")
        # Comprueba que sea VERDADERO: settings.USE_TZ
        self.assertTrue(settings.USE_TZ)

    # PRUEBA: comprueba que hora de corte respeta cambio de horario.
    def test_hora_de_corte_respeta_cambio_de_horario(self):
        # Septiembre 2026: el sábado 5 rige UTC-4 y el domingo 6 ya rige UTC-3 (horario de verano)
        # Comprueba que servicios.momento_corte(date(2026, 9, 5)).astimezone(dt_timezone.utc).hour sea igual a 0
        self.assertEqual(servicios.momento_corte(date(2026, 9, 5)).astimezone(dt_timezone.utc).hour, 0)   # 20:00 -04 = 00:00 UTC
        # Comprueba que servicios.momento_corte(date(2026, 9, 6)).astimezone(dt_timezone.utc).hour sea igual a 23
        self.assertEqual(servicios.momento_corte(date(2026, 9, 6)).astimezone(dt_timezone.utc).hour, 23)  # 20:00 -03 = 23:00 UTC
        # Abril 2026: el sábado 4 rige UTC-3 y el domingo 5 vuelve a UTC-4
        # Comprueba que servicios.momento_corte(date(2026, 4, 4)).utcoffset() sea igual a timedelta(hours=-3)
        self.assertEqual(servicios.momento_corte(date(2026, 4, 4)).utcoffset(), timedelta(hours=-3))
        # Comprueba que servicios.momento_corte(date(2026, 4, 5)).utcoffset() sea igual a timedelta(hours=-4)
        self.assertEqual(servicios.momento_corte(date(2026, 4, 5)).utcoffset(), timedelta(hours=-4))

    # PRUEBA: comprueba que jornada en hora de chile y no en utc.
    def test_jornada_en_hora_de_chile_y_no_en_utc(self):
        instante = datetime(2026, 4, 5, 3, 30, tzinfo=dt_timezone.utc)   # 23:30 del 4 de abril en Chile
        # Comprueba que servicios.jornada_de(instante) sea igual a date(2026, 4, 4)
        self.assertEqual(servicios.jornada_de(instante), date(2026, 4, 4))

    # PRUEBA: comprueba que aviso de corte el dia del cambio de horario.
    def test_aviso_de_corte_el_dia_del_cambio_de_horario(self):
        # Crea un registro de Asignacion de prueba
        Asignacion.objects.create(activo=self.grua, contrato=self.norte, desde=date(2026, 9, 1), hasta=date(2026, 9, 10),
                                  creada_por=self.admin)
        antes = datetime(2026, 9, 6, 22, 30, tzinfo=dt_timezone.utc)      # 19:30 en Chile (UTC-3): antes del corte
        despues = datetime(2026, 9, 6, 23, 30, tzinfo=dt_timezone.utc)    # 20:30 en Chile: después del corte
        # Comprueba que servicios.revisar_jornada(antes) sea igual a []
        self.assertEqual(servicios.revisar_jornada(antes), [])
        # Comprueba que self.grua esté en servicios.revisar_jornada(despues)
        self.assertIn(self.grua, servicios.revisar_jornada(despues))

    # PRUEBA: comprueba que reporte de la noche cuenta para la jornada chilena.
    def test_reporte_de_la_noche_cuenta_para_la_jornada_chilena(self):
        # Crea un registro de Asignacion de prueba
        Asignacion.objects.create(activo=self.grua, contrato=self.norte, desde=date(2026, 4, 1), hasta=date(2026, 4, 10),
                                  creada_por=self.admin)
        # 19:00 del 4 de abril en Chile = 22:00 UTC del mismo día
        Lectura.objects.create(activo=self.grua, valor=300, autor=self.admin, fecha=datetime(2026, 4, 4, 22, 0, tzinfo=dt_timezone.utc))
        corte = datetime(2026, 4, 5, 0, 30, tzinfo=dt_timezone.utc)       # 21:30 del 4 de abril en Chile
        # Comprueba que self.grua NO esté en servicios.revisar_jornada(corte)
        self.assertNotIn(self.grua, servicios.revisar_jornada(corte))

    # PRUEBA: comprueba que vencimiento se evalua con la fecha chilena.
    def test_vencimiento_se_evalua_con_la_fecha_chilena(self):
        doc = DocumentoEquipo.objects.filter(activo=self.camioneta).first()  # Consulta registros de DocumentoEquipo
        # Cambia datos de DocumentoEquipo directo en la base para preparar el caso
        DocumentoEquipo.objects.filter(pk=doc.pk).update(fecha_emision=date(2025, 4, 4), fecha_vencimiento=date(2026, 4, 4))
        instante = datetime(2026, 4, 5, 3, 30, tzinfo=dt_timezone.utc)   # en UTC ya es 5; en Chile sigue siendo 4
        # Ejecuta la regla de negocio servicios.revisar_documentos
        servicios.revisar_documentos(servicios.jornada_de(instante))
        # Comprueba que el registro NO se haya guardado en la base de datos.
        self.assertFalse(Aviso.objects.filter(titulo__contains="Documento vencido", titulo__endswith="CM-01").exists())
        servicios.revisar_documentos(date(2026, 4, 5))  # Ejecuta la regla de negocio servicios.revisar_documentos
        # Comprueba que el registro SÍ exista en la base de datos.
        self.assertTrue(Aviso.objects.filter(titulo__contains="Documento vencido", titulo__endswith="CM-01").exists())


# ===========================================================================
# Datos de demostración
# ===========================================================================
# ======================================================================
# GRUPO DE PRUEBAS: PruebasDatosDemostracion (la descripción de abajo dice qué requisito verifica).
# ¿POR QUÉ ASÍ? Se comprueba que la demo trae una cuenta por rol y datos ficticios, para que la presentación funcione
# siempre igual.
class PruebasDatosDemostracion(DatosDemo):
    """RD-06 (entrega final) y pauta: datos ficticios y una cuenta por rol."""

    # PRUEBA: comprueba que flota ficticia con estructura emse.
    def test_PR21a_flota_ficticia_con_estructura_emse(self):
        call_command("cargar_flota_emse", stdout=io.StringIO())  # Ejecuta el comando 'python manage.py cargar_flota_emse'
        # Comprueba que Contrato.objects.filter(numero__startswith='CT-20').count() sea igual a 10
        self.assertEqual(Contrato.objects.filter(numero__startswith="CT-20").count(), 10)
        grua = Activo.objects.get(codigo="EMS-015")  # Pide la página (GET) con el navegador de prueba
        # Comprueba que (grua.marca, grua.modelo, grua.contrato.denominacion) sea igual a ('XCMG', 'QY75KN', 'MANIOBRAS')
        self.assertEqual((grua.marca, grua.modelo, grua.contrato.denominacion), ("XCMG", "QY75KN", "MANIOBRAS"))
        # Comprueba que el valor obtenido sea igual al esperado.
        self.assertEqual((grua.unidad, grua.intervalo, grua.umbral_aviso, grua.estado), ("h", 250, 200, "disponible"))
        # Comprueba que Activo.objects.filter(codigo__startswith='EMS-').count() sea igual a 27
        self.assertEqual(Activo.objects.filter(codigo__startswith="EMS-").count(), 27)

    # PRUEBA: comprueba que carga flota es idempotente.
    def test_PR21b_carga_flota_es_idempotente(self):
        call_command("cargar_flota_emse", stdout=io.StringIO())  # Ejecuta el comando 'python manage.py cargar_flota_emse'
        call_command("cargar_flota_emse", stdout=io.StringIO())  # Ejecuta el comando 'python manage.py cargar_flota_emse'
        # Comprueba que Activo.objects.filter(codigo__startswith='EMS-').count() sea igual a 27
        self.assertEqual(Activo.objects.filter(codigo__startswith="EMS-").count(), 27)
        # Comprueba que Asignacion.objects.filter(activo__codigo__startswith='EMS-').count() sea igual a 27
        self.assertEqual(Asignacion.objects.filter(activo__codigo__startswith="EMS-").count(), 27)

    # PRUEBA: comprueba que operador maniobras solo ve su contrato.
    def test_operador_maniobras_solo_ve_su_contrato(self):
        call_command("cargar_flota_emse", stdout=io.StringIO())  # Ejecuta el comando 'python manage.py cargar_flota_emse'
        # Inicia sesión como 'operador_maniobras'.
        r = self.entrar("operador_maniobras").get(reverse("panel"))
        # Comprueba que la página MUESTRE "MANIOBRAS".
        self.assertContains(r, "MANIOBRAS")
        # Comprueba que r.context['total_equipos'] sea igual a 8
        self.assertEqual(r.context["total_equipos"], 8)

    # PRUEBA: comprueba que una cuenta por rol con rut y correo ficticios.
    def test_una_cuenta_por_rol_con_rut_y_correo_ficticios(self):
        # Revisa el rol de cada cuenta de demo
        for usuario, rol in [("operador", "Operador"), ("mantencion", "Mantenimiento"), ("bodega", "Bodega"),
                             ("hseq", "HSEQ"), ("admin", "Administrador")]:
            u = User.objects.get(username=usuario)  # Pide la página (GET) con el navegador de prueba
            # Comprueba que rol_de(u) sea igual a rol
            self.assertEqual(rol_de(u), rol)
            # Comprueba que sea VERDADERO: u.email.endswith('@siga-emse.test')
            self.assertTrue(u.email.endswith("@siga-emse.test"))
            normalizar_rut(u.perfil.rut)  # El RUT guardado debe ser válido

    # PRUEBA: comprueba que panel de mantenimiento.
    def test_PR22e_panel_de_mantenimiento(self):
        # Inicia sesión como 'mantencion'.
        r = self.entrar("mantencion").get(reverse("panel"))
        # Comprueba que self.ot_gr01 esté en list(r.context['mis_ot'])
        self.assertIn(self.ot_gr01, list(r.context["mis_ot"]))
        # Comprueba que la página MUESTRE "Ruido leve en frenos".
        self.assertContains(r, "Ruido leve en frenos")
        # Comprueba que r.context['kpi_disponibles'] sea igual a 3
        self.assertEqual(r.context["kpi_disponibles"], 3)
        # Comprueba que r.context['kpi_detenidos'] sea igual a 1
        self.assertEqual(r.context["kpi_detenidos"], 1)

    # PRUEBA: comprueba que bodega ve repuestos pendientes.
    def test_PR22f_bodega_ve_repuestos_pendientes(self):
        # Inicia sesión como 'bodega'.
        r = self.entrar("bodega").get(reverse("panel"))
        # Comprueba que r.context['kpi_solicitados'] sea igual a 2
        self.assertEqual(r.context["kpi_solicitados"], 2)
        # Comprueba que la página MUESTRE "Bomba de agua".
        self.assertContains(r, "Bomba de agua")


# ======================================================================
# GRUPO DE PRUEBAS: PruebasRevisionEntradasV22 (revisión del 2 de diciembre).
# Cada prueba corresponde a un problema encontrado al intentar "romper" los formularios. Si alguna vez
# vuelve a aparecer el problema, la prueba falla (prueba de regresión).
from .forms import ActivoForm, DocumentoForm, ItemOTForm, ConsultaFlotaForm  # noqa: E402
from .validadores import COSTO_MAXIMO, LECTURA_MAXIMA  # noqa: E402


# ¿POR QUÉ ASÍ? Una prueba por cada defecto encontrado en la revisión de entradas v2.2: si alguien vuelve a introducir
# el defecto, la prueba falla (prueba de regresión).
@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class PruebasRevisionEntradasV22(DatosDemo):
    """v2.2: validación de entradas (textos, números, fechas, archivos), roles y casos límite."""

    # Ayudante: datos válidos del formulario de equipo (se cambian solo los campos de cada prueba).
    # ¿POR QUÉ ASÍ? Datos válidos de un equipo para la pantalla de registro; cada prueba rompe solo un campo.
    def datos_equipo(self, **kw):
        # Prepara d para la prueba
        d = {"codigo": "ZZ-99", "nombre": "Grúa nueva", "tipo": tipo("Grúa").pk, "marca": "Toyota", "modelo": "8FG25",
             "anio": 2020, "unidad": "h", "intervalo": 250, "umbral_aviso": 200, "ultima_mantencion_en": 0, "lectura_actual": 0}
        d.update(kw)  # Reemplaza solo los campos que esta prueba quiere cambiar
        return d  # Devuelve los datos listos para el formulario

    # ¿POR QUÉ ASÍ? Envía el formulario y devuelve los errores del formulario para revisar el mensaje de un campo
    # específico.
    def errores_equipo(self, instancia=None, **kw):  # Ayudante errores_equipo: prepara datos o pasos que se repiten
        # Arma el formulario ActivoForm con datos de prueba
        f = ActivoForm(self.datos_equipo(**kw), {"foto": imagen_png()}, instance=instancia)
        f.is_valid()  # Ejecuta las validaciones (llena .errors)
        return f.errors  # Devuelve el resultado al que llamó

    # ---------- Textos ----------
    # PRUEBA: comprueba que nombre y apellido de una cuenta rechazan números y símbolos, y aceptan tildes, apóstrofo y guion.
    def test_nombre_y_apellido_solo_letras(self):
        # Prepara base para la prueba
        base = {"username": "nuevo1", "rut": "12.345.678-5", "email": "n1@x.cl", "rol": "Mantenimiento",
                "password1": "ClaveSegura#2026", "password2": "ClaveSegura#2026"}
        for malo in ("Juan123", "@@@", "<b>Ana</b>", "12345"):  # Repite la comprobación para cada malo
            # Arma el formulario CuentaForm con datos de prueba
            f = CuentaForm({**base, "first_name": malo, "last_name": "Soto"})
            # Comprueba que sea FALSO (rechazado): f.is_valid()
            self.assertFalse(f.is_valid(), malo)
            # Comprueba que el error salga junto al campo 'first_name'.
            self.assertIn("first_name", f.errors)
        # Arma el formulario CuentaForm con datos de prueba
        f = CuentaForm({**base, "first_name": "  María   José ", "last_name": "O'Higgins-Pérez"})
        # Comprueba que sea VERDADERO (aceptado): nombres reales con tildes, apóstrofo y guion.
        self.assertTrue(f.is_valid(), f.errors)
        # Comprueba que los espacios sobrantes se limpien: '  María   José ' -> 'María José'.
        self.assertEqual(f.cleaned_data["first_name"], "María José")

    # PRUEBA: comprueba que marca, faena, combustible y nombre del equipo exigen al menos una letra y no aceptan < >.
    def test_textos_del_equipo_exigen_letras(self):
        for campo in ("nombre", "marca", "faena", "combustible"):  # Repite la comprobación para cada campo
            for malo in ("@@@", "12345", "<script>x</script>"):  # Repite la comprobación para cada malo
                # Comprueba que el campo quede con error.
                self.assertIn(campo, self.errores_equipo(**{campo: malo}), f"{campo}={malo}")
        # Comprueba que un texto real se acepte: marca del catálogo con su modelo y faena con número.
        self.assertEqual(self.errores_equipo(marca="Mercedes-Benz", modelo="Actros", faena="Faena 2 Norte"), {})

    # PRUEBA: comprueba que la patente solo acepta letras, números y guion (y se guarda en mayúsculas).
    def test_patente_formato(self):
        for malo in ("@@@", "🚚", "AB_12", "AB/12"):  # Repite la comprobación para cada malo
            # Comprueba que la patente con símbolos se rechace.
            self.assertIn("codigo", self.errores_equipo(codigo=malo), malo)
        # Arma el formulario ActivoForm con datos de prueba
        f = ActivoForm(self.datos_equipo(codigo=" ab-cd 12 "), {"foto": imagen_png()})
        # Comprueba que se acepte y quede 'AB-CD12'.
        self.assertTrue(f.is_valid(), f.errors)
        self.assertEqual(f.cleaned_data["codigo"], "AB-CD12")  # Usa el ayudante assertEqual de esta clase de pruebas

    # PRUEBA: comprueba que proveedor, ítem y denominación del contrato exigen letras.
    def test_textos_de_item_y_contrato(self):
        from .forms import ContratoForm  # Herramienta usada por las pruebas
        # Arma el formulario ItemOTForm con datos de prueba
        f = ItemOTForm({"categoria": "repuestos", "descripcion": "@@@", "proveedor": "12345", "cantidad": "1",
                        "costo_previsto": 1000, "estado": "solicitado"})
        f.is_valid()  # Ejecuta las validaciones (llena .errors)
        # Comprueba que el ítem y el proveedor queden con error.
        self.assertIn("descripcion", f.errors)
        self.assertIn("proveedor", f.errors)  # Usa el ayudante assertIn de esta clase de pruebas
        f = ContratoForm({"numero": "CT-77", "denominacion": "@@@"})  # Arma el formulario ContratoForm con datos de prueba
        # Comprueba que la denominación '@@@' se rechace.
        self.assertFalse(f.is_valid())

    # ---------- Números ----------
    # PRUEBA: comprueba que la cantidad de un repuesto debe ser un número mayor que 0 (con unidad opcional).
    def test_cantidad_de_item(self):
        # Prepara base para la prueba
        base = {"categoria": "repuestos", "descripcion": "Aceite", "costo_previsto": 1000, "estado": "solicitado"}
        for malo in ("abc", "-3", "0", "0,0", "1e3", ""):  # Repite la comprobación para cada malo
            # Comprueba que se rechace la cantidad mala.
            self.assertFalse(ItemOTForm({**base, "cantidad": malo}).is_valid(), malo)
        for bueno in ("2", "1,5", "20 L", "3 kg"):  # Repite la comprobación para cada bueno
            # Comprueba que se acepte la cantidad válida (como el registro '20 L' que ya existe).
            self.assertTrue(ItemOTForm({**base, "cantidad": bueno}).is_valid(), bueno)

    # PRUEBA: comprueba que el año del equipo va de 1980 (v2.3) al próximo año.
    def test_anio_del_equipo(self):
        for malo in (0, 1950, 1979, 3000, HOY().year + 2):  # Repite la comprobación para cada malo
            # Comprueba que el año fuera de rango se rechace.
            self.assertIn("anio", self.errores_equipo(anio=malo), malo)
        # Comprueba que 1980 y el próximo año se acepten.
        self.assertEqual(self.errores_equipo(anio=1980), {})
        # Usa el ayudante assertEqual de esta clase de pruebas
        self.assertEqual(self.errores_equipo(anio=HOY().year + 1), {})

    # PRUEBA: comprueba que el intervalo y el aviso deben ser mayores que 0.
    def test_intervalo_y_aviso_mayores_que_cero(self):
        # Comprueba que intervalo 0 se rechace.
        self.assertIn("intervalo", self.errores_equipo(intervalo=0, umbral_aviso=0))
        # Comprueba que aviso 0 se rechace.
        self.assertIn("umbral_aviso", self.errores_equipo(umbral_aviso=0))

    # PRUEBA: comprueba que la última mantención no puede quedar mayor que la lectura actual.
    def test_ultima_mantencion_no_supera_lectura_actual(self):
        # Comprueba que el error salga en 'ultima_mantencion_en'.
        self.assertIn("ultima_mantencion_en", self.errores_equipo(ultima_mantencion_en=5000, lectura_actual=100))

    # PRUEBA: comprueba que al EDITAR un equipo la lectura actual no puede bajar (la regla del reporte de entrega no se salta).
    def test_editar_equipo_no_baja_la_lectura(self):
        c = self.entrar("admin")  # Inicia sesión como 'admin' (navegador de prueba)
        url = reverse("activo_editar", args=[self.camioneta.pk])  # Prepara url usando reverse
        # Prepara datos para la prueba
        datos = {**self.datos_equipo(codigo="CM-01", tipo=self.camioneta.tipo_id, unidad="km", intervalo=10000,
                                     umbral_aviso=9500, ultima_mantencion_en=0, lectura_actual=10)}
        r = c.post(url, datos, follow=True)  # Pide la página (POST) con el navegador de prueba
        self.camioneta.refresh_from_db()  # Vuelve a leer self.camioneta desde la base para ver lo que quedó guardado
        # Comprueba que la página MUESTRE el error.
        self.assertContains(r, "La lectura actual no puede bajar")
        # Comprueba que la lectura siga en 9.620 km.
        self.assertEqual(self.camioneta.lectura_actual, 9620)

    # PRUEBA: comprueba que el reporte de entrega rechaza lecturas sobre el máximo y pide justificar un salto muy grande.
    def test_reporte_lectura_maxima_y_salto(self):
        c = self.entrar("operador")  # Inicia sesión como 'operador' (navegador de prueba)
        def enviar(valor, **kw):  # Función de apoyo enviar
            # Devuelve el resultado al que llamó
            return c.post(reverse("reporte_entrega"), {"activo": self.camioneta.pk, "valor": valor, "condicion": "operativo",
                                                       "uuid_envio": str(uuid.uuid4()), **kw})
        r = enviar(LECTURA_MAXIMA + 1)  # Prepara r usando enviar
        # Comprueba que la página MUESTRE el error de máximo.
        self.assertContains(r, "no puede superar")
        r = enviar(9620 + 20000)  # Prepara r usando enviar
        # Comprueba que un salto de 20.000 km sin justificar muestre el error.
        self.assertContains(r, "supera en más de 5.000")
        # Comprueba que el registro NO se haya guardado en la base de datos.
        self.assertFalse(Lectura.objects.filter(valor=29620).exists())
        r = enviar(9620 + 20000, justificacion="Equipo volvió de traslado largo sin reportes")  # Prepara r usando enviar
        # Comprueba que, con justificación, se acepte (redirige).
        self.assertEqual(r.status_code, 302)

    # PRUEBA: comprueba que los costos tienen máximo y que el costo estimado no puede ser 0.
    def test_costos_maximo_y_estimado_minimo(self):
        # Prepara base para la prueba
        base = {"categoria": "repuestos", "descripcion": "Aceite", "cantidad": "1", "estado": "solicitado"}
        # Comprueba que un costo de $99 mil millones se rechace.
        self.assertFalse(ItemOTForm({**base, "costo_previsto": COSTO_MAXIMO + 1}).is_valid())
        c = self.entrar("mantencion")  # Inicia sesión como 'mantencion' (navegador de prueba)
        # Envía (POST) el formulario de la página 'crear_ot_preventiva'
        r = c.post(reverse("crear_ot_preventiva", args=[self.camioneta.pk]), {"costo_estimado": 0})
        # Comprueba que con costo estimado $0 NO se cree la OT (se saltaría la regla del 15 %).
        self.assertEqual(r.status_code, 200)
        # Usa el ayudante assertFalse de esta clase de pruebas
        self.assertFalse(self.camioneta.ordenes.filter(tipo="preventiva").exclude(estado="cerrada").exists())

    # ---------- Fechas ----------
    # PRUEBA: comprueba que la OT no acepta fechas absurdas ni término en el futuro.
    def test_fechas_de_ot(self):
        ot = self.ot_gr01  # Prepara ot para la prueba
        # Prueba fechas absurdas en cada campo
        for campo, valor in (("fecha_inicio", date(1900, 1, 1)), ("fecha_inicio", date(2999, 12, 31)),
                             ("fecha_termino", HOY() + timedelta(days=10))):
            # Arma el formulario OrdenTrabajoForm con datos de prueba
            f = OrdenTrabajoForm(datos_ot(ot, **{campo: valor.isoformat()}), instance=ot)
            # Comprueba que la fecha quede con error.
            self.assertFalse(f.is_valid(), f"{campo}={valor}")
            self.assertIn(campo, f.errors)  # Usa el ayudante assertIn de esta clase de pruebas

    # PRUEBA: comprueba que no se sube un documento vencido, emitido en el futuro o con vigencia absurda.
    def test_fechas_de_documento(self):
        t = TipoDocumento.objects.first()  # Prepara t para la prueba
        def errores(emision, vence):  # Función de apoyo errores
            # Arma el formulario DocumentoForm con datos de prueba
            f = DocumentoForm({"tipo": t.pk, "fecha_emision": emision, "fecha_vencimiento": vence}, {"archivo": pdf_subido()})
            f.is_valid()  # Ejecuta las validaciones (llena .errors)
            return f.errors  # Devuelve el resultado al que llamó
        # Comprueba que el documento ya vencido se rechace.
        self.assertIn("fecha_vencimiento", errores(HOY() - timedelta(days=400), HOY() - timedelta(days=5)))
        # Comprueba que la emisión futura se rechace.
        self.assertIn("fecha_emision", errores(HOY() + timedelta(days=30), HOY() + timedelta(days=300)))
        # Comprueba que una vigencia de 50 años se rechace.
        self.assertIn("fecha_vencimiento", errores(HOY(), HOY() + timedelta(days=365 * 50)))
        # Comprueba que un documento normal se acepte.
        self.assertEqual(errores(HOY() - timedelta(days=10), HOY() + timedelta(days=355)), {})

    # ---------- Archivos ----------
    # PRUEBA: comprueba que el documento solo acepta PDF, JPG, PNG o WEBP (no GIF, audio WAV ni video AVI).
    def test_tipos_de_archivo_del_documento(self):
        t = TipoDocumento.objects.first()  # Prepara t para la prueba
        # Prepara datos para la prueba
        datos = {"tipo": t.pk, "fecha_emision": HOY() - timedelta(days=1), "fecha_vencimiento": HOY() + timedelta(days=300)}
        # Archivos que NO deben aceptarse (GIF, audio, video...)
        for nombre, contenido in (("a.gif", b"GIF89a......"), ("a.wav", b"RIFF\x00\x00\x00\x00WAVEfmt "),
                                  ("a.avi", b"RIFF\x00\x00\x00\x00AVI LIST"), ("a.pdf", b"MZ\x90\x00 ejecutable")):
            # Arma el formulario DocumentoForm con datos de prueba
            f = DocumentoForm(datos, {"archivo": SimpleUploadedFile(nombre, contenido)})
            # Comprueba que el archivo falso se rechace.
            self.assertFalse(f.is_valid(), nombre)
        webp = SimpleUploadedFile("a.webp", b"RIFF\x00\x00\x00\x00WEBPVP8 ")  # Prepara webp usando SimpleUploadedFile
        # Comprueba que un WEBP real (RIFF + WEBP) sí se acepte.
        self.assertTrue(DocumentoForm(datos, {"archivo": webp}).is_valid())

    # PRUEBA: comprueba que el manual del equipo debe ser un PDF de verdad.
    def test_manual_debe_ser_pdf(self):
        # Arma el formulario ActivoForm con datos de prueba
        f = ActivoForm(self.datos_equipo(), {"foto": imagen_png(), "manual": SimpleUploadedFile("m.pdf", b"MZ ejecutable")})
        # Comprueba que el manual falso quede con error.
        self.assertFalse(f.is_valid())
        self.assertIn("manual", f.errors)  # Usa el ayudante assertIn de esta clase de pruebas
        # Arma el formulario ActivoForm con datos de prueba
        f = ActivoForm(self.datos_equipo(), {"foto": imagen_png(), "manual": pdf_subido("m.pdf")})
        # Comprueba que un PDF real se acepte.
        self.assertTrue(f.is_valid(), f.errors)

    # ---------- Roles y casos de uso ----------
    # PRUEBA: comprueba que el responsable de una OT solo puede ser alguien de Mantenimiento.
    def test_responsable_solo_mantenimiento(self):
        f = OrdenTrabajoForm(instance=self.ot_gr01)  # Arma el formulario OrdenTrabajoForm con datos de prueba
        nombres = set(f.fields["responsable"].queryset.values_list("username", flat=True))  # Prepara nombres usando set
        # Comprueba que 'operador' y 'bodega' NO estén en la lista.
        self.assertNotIn("operador", nombres)
        self.assertNotIn("bodega", nombres)  # Usa el ayudante assertNotIn de esta clase de pruebas
        # Comprueba que 'mantencion' esté en la lista.
        self.assertIn("mantencion", nombres)

    # PRUEBA: comprueba que Bodega no puede cambiar el estado, el responsable ni las fechas de una OT (solo ítems y costos).
    def test_bodega_no_cambia_datos_de_la_ot(self):
        ot = self.ot_gr01  # Prepara ot para la prueba
        antes = (ot.estado, ot.responsable_id, ot.fecha_inicio, ot.diagnostico)  # Prepara antes para la prueba
        # Como 'bodega', envía el formulario de la página 'editar_ot'
        r = self.entrar("bodega").post(reverse("editar_ot", args=[ot.pk]),
                                       datos_ot(ot, estado="espera", diagnostico="Cambiado por bodega", accion="guardar"))
        ot.refresh_from_db()  # Vuelve a leer ot desde la base para ver lo que quedó guardado
        # Comprueba que se guardó (bodega sí puede guardar sus ítems)...
        self.assertEqual(r.status_code, 302)
        # ...pero que los datos de la OT NO cambiaron.
        self.assertEqual((ot.estado, ot.responsable_id, ot.fecha_inicio, ot.diagnostico), antes)

    # PRUEBA: comprueba que el administrador no puede quitarse su propio rol, ni dejar el sistema sin administradores.
    def test_admin_no_se_quita_su_rol(self):
        c = self.entrar("admin")  # Inicia sesión como 'admin' (navegador de prueba)
        # Envía (POST) el formulario de la página 'usuario_editar'
        r = c.post(reverse("usuario_editar", args=[self.admin.pk]),
                   {"first_name": "María", "last_name": "Soto", "rut": "55.555.555-5", "email": "admin@siga-emse.test",
                    "rol": "Operador", "contratos": [self.norte.pk]})
        # Comprueba que la página MUESTRE el error.
        self.assertContains(r, "No puede quitarse su propio rol de Administrador")
        # Comprueba que siga siendo Administrador.
        self.assertTrue(self.admin.groups.filter(name="Administrador").exists())
        # Arma el formulario CuentaForm con datos de prueba
        f = CuentaForm({"first_name": "María", "last_name": "Soto", "rut": "55.555.555-5", "email": "admin@siga-emse.test",
                        "rol": "Bodega"}, usuario=self.admin, editor=User.objects.get(username="mantencion"))
        # Comprueba que, siendo el único administrador, nadie pueda quitarle el rol.
        self.assertFalse(f.is_valid())
        self.assertIn("único administrador", str(f.errors["rol"]))  # Usa el ayudante assertIn de esta clase de pruebas

    # PRUEBA: comprueba que 5 claves malas desde OTRO equipo (otra IP) no bloquean la cuenta de la persona real.
    def test_bloqueo_no_afecta_a_otra_ip(self):
        atacante = Client(REMOTE_ADDR="10.0.0.66")  # Prepara atacante usando Client
        for _ in range(6):  # Repite la comprobación para cada _
            # Envía (POST) el formulario de la página 'login'
            atacante.post(reverse("login"), {"username": "admin", "password": "mala"})
        # Envía (POST) el formulario de la página 'login'
        r = atacante.post(reverse("login"), {"username": "admin", "password": CLAVE})
        # Comprueba que el atacante SÍ quedó bloqueado (vuelve al login aunque ahora use la clave correcta).
        self.assertEqual(r["Location"], reverse("login"))
        # Prepara r usando Client
        r = Client(REMOTE_ADDR="10.0.0.1").post(reverse("login"), {"username": "admin", "password": CLAVE})
        # Comprueba que la persona real, desde su equipo, entra al panel.
        self.assertEqual(r["Location"], reverse("panel"))

    # PRUEBA: comprueba que la consulta de flota no ofrece contratos desactivados.
    def test_consulta_flota_sin_contratos_desactivados(self):
        # Crea un registro de Contrato de prueba
        apagado = Contrato.objects.create(numero="CT-OFF", denominacion="CONTRATO APAGADO", activo=False)
        # Comprueba que el contrato desactivado NO esté entre las opciones.
        self.assertNotIn(apagado, ConsultaFlotaForm().fields["contrato"].queryset)

    # PRUEBA: comprueba que el buscador vacío pide escribir algo (antes decía «No se encontró ningún equipo para «»»).
    def test_buscador_vacio(self):
        r = self.entrar("admin").get(reverse("buscar"), {"q": "   "}, follow=True)  # Como 'admin', abre la página 'buscar'
        # Comprueba que la página MUESTRE el mensaje de ayuda.
        self.assertContains(r, "Escriba una patente o el nombre de un equipo")
        # Comprueba que la página NO muestre «».
        self.assertNotContains(r, "«»")

    # PRUEBA: comprueba que un contrato con asignaciones vigentes no se puede desactivar.
    def test_no_desactiva_contrato_con_asignaciones_vigentes(self):
        # Como 'admin', envía el formulario de la página 'catalogo_activar'
        r = self.entrar("admin").post(reverse("catalogo_activar", args=["contratos", self.norte.pk]), follow=True)
        self.norte.refresh_from_db()  # Vuelve a leer self.norte desde la base para ver lo que quedó guardado
        # Comprueba que la página MUESTRE el aviso y que el contrato siga vigente.
        self.assertContains(r, "tiene asignaciones vigentes")
        self.assertTrue(self.norte.activo)  # Usa el ayudante assertTrue de esta clase de pruebas

    # PRUEBA: comprueba que suspender una asignación sin motivo (o solo espacios) no la suspende.
    def test_suspender_sin_motivo(self):
        asig = Asignacion.objects.filter(estado="vigente").first()  # Consulta registros de Asignacion
        for motivo in ("", "   "):  # Repite la comprobación para cada motivo
            # Como 'admin', envía el formulario de la página 'suspender_asignacion'
            self.entrar("admin").post(reverse("suspender_asignacion", args=[asig.pk]), {"motivo": motivo})
            asig.refresh_from_db()  # Vuelve a leer asig desde la base para ver lo que quedó guardado
            # Comprueba que siga vigente.
            self.assertEqual(asig.estado, "vigente")

    # PRUEBA: comprueba que el admin técnico de Django (/admin/) es solo de consulta para OT, lecturas y documentos.
    def test_admin_tecnico_no_salta_reglas(self):
        c = self.entrar("admin")  # Inicia sesión como 'admin' (navegador de prueba)
        # Intenta editar desde el admin técnico cada tipo de registro
        for nombre, obj in (("admin:core_ordentrabajo_change", self.ot_gr01), ("admin:core_lectura_change", Lectura.objects.first()),
                            ("admin:core_documentoequipo_change", DocumentoEquipo.objects.first())):
            # Pide la página (POST) con el navegador de prueba
            r = c.post(reverse(nombre, args=[obj.pk]), {"estado": "cerrada", "valor": 1})
            # Comprueba que el servidor responda 403 (no se puede modificar desde el admin).
            self.assertEqual(r.status_code, 403, nombre)
        self.ot_gr01.refresh_from_db()  # Vuelve a leer self.ot_gr01 desde la base para ver lo que quedó guardado
        # Comprueba que la OT siga abierta.
        self.assertNotEqual(self.ot_gr01.estado, "cerrada")


from .forms import EvidenciasForm, MAX_FOTOS  # noqa: E402


# ¿POR QUÉ ASÍ? Crea imágenes REALES en distintos formatos (GIF, BMP...) para probar que se rechazan por su contenido
# y no por su nombre.
def imagen_en(formato, nombre, lado=20):
    """Ayudante: crea una imagen REAL en el formato pedido (GIF, BMP, JPEG, WEBP...)."""
    buf = io.BytesIO()  # Prepara buf para la prueba
    Image.new("RGB", (lado, lado), (30, 90, 160)).save(buf, formato)  # Llama a Image.new
    return SimpleUploadedFile(nombre, buf.getvalue())  # Devuelve el resultado al que llamó


# ¿POR QUÉ ASÍ? Pruebas de fotos v2.2: formato, peso, medidas y máximo 5 por OT o por reporte.
class PruebasFotosV22(DatosDemo):
    """v2.2: fotos de evidencia y de reportes: formato, peso, medidas y máximo 5 por OT o por reporte."""

    # PRUEBA: comprueba que solo se aceptan JPG, PNG y WEBP (aunque GIF y BMP sean imágenes reales).
    def test_formatos_de_foto(self):
        for formato, nombre in (("GIF", "a.gif"), ("BMP", "a.bmp"), ("TIFF", "a.tif")):  # Formatos que deben rechazarse
            # Arma el formulario EvidenciasForm con datos de prueba
            f = EvidenciasForm({}, {"evidencias": [imagen_en(formato, nombre)]})
            # Comprueba que sea FALSO (rechazado) y que diga qué formatos sirven.
            self.assertFalse(f.is_valid(), formato)
            # Usa el ayudante assertIn de esta clase de pruebas
            self.assertIn("JPG, PNG o WEBP", str(f.errors["evidencias"]))
        for formato, nombre in (("JPEG", "a.jpg"), ("PNG", "a.png"), ("WEBP", "a.webp")):  # Formatos que deben aceptarse
            # Comprueba que sea VERDADERO (aceptado).
            self.assertTrue(EvidenciasForm({}, {"evidencias": [imagen_en(formato, nombre)]}).is_valid(), formato)

    # PRUEBA: comprueba que una foto con medidas absurdas (más de 10.000 px por lado) se rechaza.
    def test_medidas_maximas(self):
        # Arma el formulario EvidenciasForm con datos de prueba
        f = EvidenciasForm({}, {"evidencias": [imagen_en("PNG", "enorme.png", lado=10001)]})
        self.assertFalse(f.is_valid())  # Usa el ayudante assertFalse de esta clase de pruebas
        self.assertIn("píxeles", str(f.errors["evidencias"]))  # Usa el ayudante assertIn de esta clase de pruebas

    # PRUEBA: comprueba que en un mismo envío no se pueden subir más de 5 fotos (OT y reporte de entrega).
    def test_maximo_cinco_por_envio(self):
        seis = [imagen_png(f"f{i}.png") for i in range(MAX_FOTOS + 1)]  # Prepara seis para la prueba
        f = EvidenciasForm({}, {"evidencias": seis})  # Arma el formulario EvidenciasForm con datos de prueba
        self.assertFalse(f.is_valid())  # Usa el ayudante assertFalse de esta clase de pruebas
        # Usa el ayudante assertIn de esta clase de pruebas
        self.assertIn("como máximo 5 fotos", str(f.errors["evidencias"]))
        # Arma el formulario ReporteEntregaForm con datos de prueba
        r = ReporteEntregaForm({}, {"fotos": [imagen_png(f"r{i}.png") for i in range(MAX_FOTOS + 1)]})
        r.is_valid()  # Ejecuta las validaciones (llena .errors)
        # Comprueba que el reporte también marque error en 'fotos'.
        self.assertIn("como máximo 5 fotos", str(r.errors["fotos"]))
        # Comprueba que exactamente 5 sí se acepten.
        self.assertTrue(EvidenciasForm({}, {"evidencias": seis[:MAX_FOTOS]}).is_valid())

    # PRUEBA: comprueba que una OT nunca supere 5 fotos en total, aunque se suban de a poco.
    def test_maximo_cinco_por_ot_en_total(self):
        ot = self.ot_gr01  # Prepara ot para la prueba
        c = self.entrar("mantencion")  # Inicia sesión como 'mantencion' (navegador de prueba)
        for i in range(4):  # Repite la comprobación para cada i
            # Crea un registro de EvidenciaOT de prueba
            EvidenciaOT.objects.create(orden=ot, imagen=imagen_png(f"antes{i}.png"))
        # Envía (POST) el formulario de la página 'editar_ot'
        r = c.post(reverse("editar_ot", args=[ot.pk]),
                   datos_ot(ot, evidencias=[imagen_png("x.png"), imagen_png("y.png")], accion="guardar"))
        # Comprueba que muestre el error y diga cuántas quedan disponibles.
        self.assertContains(r, "puede agregar 1 más")
        # Comprueba que NO se guardó ninguna de las dos (se rechaza el envío completo).
        self.assertEqual(ot.evidencias.count(), 4)
        # Envía (POST) el formulario de la página 'editar_ot'
        r = c.post(reverse("editar_ot", args=[ot.pk]), datos_ot(ot, evidencias=[imagen_png("z.png")], accion="guardar"))
        # Comprueba que la quinta sí se acepte.
        self.assertEqual(r.status_code, 302)
        self.assertEqual(ot.evidencias.count(), 5)  # Usa el ayudante assertEqual de esta clase de pruebas


# ¿POR QUÉ ASÍ? Cada observación de la segunda revisión del equipo queda con su prueba: si alguien vuelve a
# introducir el problema (textos de ayuda contradictorios, filtros que no funcionan en Android), la suite lo detecta.
class PruebasRevisionCompaneroV221(DatosDemo):
    """v2.2.1: observaciones de la segunda revisión del equipo (textos de ayuda coherentes y filtros al escribir)."""

    # PRUEBA: comprueba que la OT ya no muestra dos textos de ayuda que se contradicen sobre los formatos de foto.
    def test_ayuda_de_fotos_coherente(self):
        r = self.entrar("mantencion").get(reverse("editar_ot", args=[self.ot_gr01.pk]))
        self.assertContains(r, "JPG, PNG o WEBP")
        self.assertNotContains(r, "JPG o PNG")

    # PRUEBA: comprueba que el JavaScript trae los filtros al escribir (nombre, código, números) usando el evento 'input'.
    def test_filtros_al_escribir_en_app_js(self):
        js = (RAIZ / "core" / "static" / "core" / "app.js").read_text(encoding="utf-8")
        for clave in ("NO_PERMITIDO", "first_name: \"nombre\"", "codigo: \"codigo\"", "el.inputMode = \"numeric\"",
                      "document.addEventListener(\"input\""):
            self.assertIn(clave, js)
        # Ya no se bloquean teclas con keydown (en Android no informa la tecla).
        self.assertNotIn("[\"e\", \"E\", \"+\", \"-\", \".\", \",\"].includes(e.key)", js)

    # PRUEBA: comprueba que el filtro no toca el usuario del inicio de sesión y que explica lo que quita.
    # ¿POR QUÉ ASÍ? Se revisa el TEXTO de app.js (no se ejecuta en un navegador): la suite de Django no corre JavaScript.
    # La prueba en navegador real quedó como evidencia aparte (evidencias/navegador_v2.2.1.txt). Además se pide la página
    # de login para confirmar que existe el id 'form-login' que el filtro usa para no tocar ese formulario.
    def test_filtro_no_toca_login_y_avisa(self):
        js = (RAIZ / "core" / "static" / "core" / "app.js").read_text(encoding="utf-8")
        self.assertIn('el.closest("#form-login")', js)
        self.assertIn("avisarFiltro(el, motivo)", js)
        self.assertIn("se quitaron los decimales", js)
        r = self.client.get(reverse("login"))
        # El formulario de login tiene el id que el filtro usa para no tocarlo.
        self.assertContains(r, 'id="form-login"')


# ======================================================================
# v2.3: cambios pedidos por el equipo (orden de la lista de equipos, avisos importantes y registro de equipos).
# ¿POR QUÉ ASÍ? Cada cambio pedido queda con su prueba: así se demuestra que funciona y, si alguien lo rompe después,
# la suite lo detecta. Se prueban también los intentos de saltarse las reglas (orden inventado, aviso de otra persona,
# modelo de otra marca, patente que no corresponde al año), porque la profe revisará el prototipo intentando forzarlo.
@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class PruebasCambiosV23(DatosDemo):
    """v2.3: orden de la lista de equipos, avisos (abrir = leído, importantes) y desplegables al registrar equipo."""

    # ---------- Lista de equipos: orden ----------
    # PRUEBA: comprueba que la lista de equipos se puede ordenar por código, fecha de registro y lectura.
    def test_orden_de_la_lista_de_equipos(self):
        c = self.entrar("mantencion")  # Mantenimiento ve todos los equipos
        # Por código (orden por defecto): A-Z.
        codigos = [a.codigo for a in c.get(reverse("lista_activos")).context["activos"]]
        self.assertEqual(codigos, sorted(codigos))
        # Fecha de registro, más recientes primero: el último equipo creado sale primero.
        r = c.get(reverse("lista_activos"), {"orden": "recientes"})
        self.assertEqual(r.context["activos"][0].pk, Activo.objects.order_by("-pk").first().pk)
        # Lectura actual, mayor primero.
        lecturas = [a.lectura_actual for a in c.get(reverse("lista_activos"), {"orden": "lectura"}).context["activos"]]
        self.assertEqual(lecturas, sorted(lecturas, reverse=True))
        # Próxima mantención más cercana primero: lo que falta va de menor a mayor.
        faltan = [a.proxima_mantencion - a.lectura_actual for a in c.get(reverse("lista_activos"), {"orden": "proxima"}).context["activos"]]
        self.assertEqual(faltan, sorted(faltan))
        # La pantalla muestra el desplegable «Ordenar por».
        self.assertContains(c.get(reverse("lista_activos")), 'name="orden"')

    # PRUEBA: comprueba que un orden inventado en la dirección no rompe la página (se usa el orden por código).
    def test_orden_inventado_no_rompe(self):
        c = self.entrar("mantencion")
        for malo in ("password", "-codigo; DROP TABLE", "__class__"):  # Intentos de ordenar por cualquier cosa
            r = c.get(reverse("lista_activos"), {"orden": malo})
            self.assertEqual(r.status_code, 200, malo)  # La página abre igual
            self.assertEqual(r.context["orden"], "codigo", malo)  # Y usa el orden por defecto

    # ---------- Avisos ----------
    # Ayudante: crea un aviso para un usuario.
    def aviso(self, usuario="admin", **kw):
        datos = {"evento": 6, "titulo": "OT cerrada de prueba", "url": reverse("lista_ordenes")}
        datos.update(kw)
        return Aviso.objects.create(usuario=User.objects.get(username=usuario), **datos)

    # PRUEBA: comprueba que ya no existe «Marcar todos como leídos» y que ver la lista NO marca avisos como leídos.
    def test_no_hay_marcar_todos(self):
        a = self.aviso()
        c = self.entrar("admin")
        r = c.get(reverse("avisos"))
        self.assertNotContains(r, "Marcar todos como leídos")
        r = c.post(reverse("avisos"))  # El POST antiguo ya no marca nada
        a.refresh_from_db()
        self.assertFalse(a.leido)

    # PRUEBA: comprueba que al abrir un aviso queda leído y lleva a su página.
    def test_abrir_aviso_lo_deja_leido(self):
        a = self.aviso()
        c = self.entrar("admin")
        r = c.post(reverse("abrir_aviso", args=[a.pk]))
        self.assertRedirects(r, reverse("lista_ordenes"), fetch_redirect_response=False)  # Va a la página del aviso
        a.refresh_from_db()
        self.assertTrue(a.leido)  # Quedó leído
        # Abrir por GET no está permitido (cambia datos): 405.
        self.assertEqual(c.get(reverse("abrir_aviso", args=[a.pk])).status_code, 405)

    # PRUEBA: comprueba que un aviso con una dirección externa no redirige fuera de SIGA (redirección abierta).
    def test_abrir_aviso_no_redirige_afuera(self):
        a = self.aviso(url="https://sitio-falso.example/robar")
        r = self.entrar("admin").post(reverse("abrir_aviso", args=[a.pk]))
        self.assertRedirects(r, reverse("avisos"), fetch_redirect_response=False)  # Vuelve a la lista, no afuera

    # PRUEBA: comprueba que nadie puede abrir ni marcar como importante el aviso de otra persona.
    def test_aviso_de_otra_persona(self):
        ajeno = self.aviso(usuario="operador")
        c = self.entrar("admin")
        self.assertEqual(c.post(reverse("abrir_aviso", args=[ajeno.pk])).status_code, 404)
        self.assertEqual(c.post(reverse("marcar_importante", args=[ajeno.pk])).status_code, 404)
        ajeno.refresh_from_db()
        self.assertFalse(ajeno.leido or ajeno.importante)  # No cambió nada

    # PRUEBA: comprueba que un aviso se marca y desmarca como importante y aparece en la pestaña «Importantes».
    def test_avisos_importantes(self):
        a, otro = self.aviso(titulo="Aviso estrella"), self.aviso(titulo="Aviso normal", clave="otro")
        c = self.entrar("admin")
        r = c.post(reverse("marcar_importante", args=[a.pk]), {"ver": "importantes"})
        self.assertRedirects(r, reverse("avisos") + "?ver=importantes", fetch_redirect_response=False)
        a.refresh_from_db()
        self.assertTrue(a.importante)
        self.assertFalse(a.leido)  # Marcar importante no lo deja leído
        r = c.get(reverse("avisos"), {"ver": "importantes"})
        self.assertContains(r, "Aviso estrella")
        self.assertNotContains(r, "Aviso normal")  # La pestaña muestra solo los importantes
        self.assertContains(r, "Importantes (1)")
        c.post(reverse("marcar_importante", args=[a.pk]))  # El mismo botón lo desmarca
        a.refresh_from_db()
        self.assertFalse(a.importante)

    # ---------- Registrar equipo: desplegables ----------
    # Ayudante: datos válidos de un equipo nuevo (camioneta con patente nueva).
    def datos_equipo(self, **kw):
        d = {"identificacion": "patente", "codigo": "BCDF12", "nombre": "Camioneta nueva", "tipo": tipo().pk,
             "marca": "Toyota", "modelo": "Hilux", "anio": 2022, "combustible": "Diésel", "unidad": "km",
             "intervalo": 10000, "umbral_aviso": 9500, "ultima_mantencion_en": 0, "lectura_actual": 0}
        d.update(kw)
        return d

    # Ayudante: valida el formulario y devuelve sus errores.
    def errores(self, instancia=None, **kw):
        f = ActivoForm(self.datos_equipo(**kw), {"foto": imagen_png()}, instance=instancia)
        f.is_valid()
        return f.errors

    # PRUEBA: comprueba que la marca, el modelo, el año y el combustible son listas desplegables en la pantalla.
    def test_pantalla_con_desplegables(self):
        r = self.entrar("admin").get(reverse("activo_nuevo"))
        for campo in ("marca", "modelo", "anio", "combustible"):
            self.assertContains(r, f'<select name="{campo}"')
        self.assertContains(r, 'id="catalogo-modelos"')  # Catálogo para el modelo que depende de la marca
        for combustible in ("Bencina", "Diésel", "Eléctrico"):
            self.assertContains(r, f'value="{combustible}"')

    # PRUEBA: comprueba que solo se aceptan marcas del catálogo y modelos de la marca elegida.
    def test_marca_y_modelo_del_catalogo(self):
        self.assertEqual(self.errores(), {})  # Toyota Hilux: válido
        self.assertIn("marca", self.errores(marca="Marca inventada"))  # Marca fuera del catálogo
        self.assertIn("modelo", self.errores(marca="Toyota", modelo="Actros"))  # Actros es de Mercedes-Benz
        self.assertIn("combustible", self.errores(combustible="Petróleo"))  # Solo Bencina, Diésel o Eléctrico

    # PRUEBA: comprueba que al editar un equipo antiguo se conservan su marca, modelo y combustible fuera del catálogo.
    def test_editar_equipo_antiguo_conserva_datos(self):
        cm01 = self.camioneta  # Marca Demo / Pick-up 4x4 (no están en el catálogo)
        cm01.combustible = "GAS"
        cm01.save()
        errores = self.errores(instancia=cm01, identificacion="codigo", codigo=cm01.codigo, marca=cm01.marca,
                               modelo=cm01.modelo, combustible="GAS", anio=2021, lectura_actual=cm01.lectura_actual)
        self.assertEqual(errores, {})

    # PRUEBA: comprueba que la patente chilena debe tener el formato que corresponde al año del equipo.
    def test_patente_segun_anio(self):
        self.assertEqual(self.errores(codigo="BCDF12", anio=2020), {})  # 2020: formato nuevo
        self.assertIn("codigo", self.errores(codigo="AB1234", anio=2020))  # 2020 con formato antiguo: imposible
        self.assertIn("codigo", self.errores(codigo="ABCD12", anio=2020))  # El formato nuevo no usa vocales
        self.assertEqual(self.errores(codigo="AB1234", anio=2005), {})  # 2005: formato antiguo
        self.assertIn("codigo", self.errores(codigo="BCDF12", anio=2005))  # 2005 con formato nuevo: no corresponde
        self.assertEqual(self.errores(codigo="AB1234", anio=2007), {})  # 2007: año del cambio, vale cualquiera
        self.assertEqual(self.errores(codigo="BCDF12", anio=2007), {})
        # El mensaje explica qué formato se espera.
        self.assertIn("4 letras sin vocales", str(self.errores(codigo="AB1234", anio=2020)["codigo"]))

    # PRUEBA: comprueba que la patente se guarda sin guiones ni espacios y que no se puede repetir escrita de otra forma.
    def test_patente_se_guarda_compacta(self):
        f = ActivoForm(self.datos_equipo(codigo="bc-df-12"), {"foto": imagen_png()})
        self.assertTrue(f.is_valid(), f.errors)
        self.assertEqual(f.save().codigo, "BCDF12")
        self.assertIn("codigo", self.errores(codigo="BCDF-12"))  # Es la misma patente: repetida

    # PRUEBA: comprueba que un equipo sin patente (grúa horquilla) usa un código interno sin regla de patente.
    def test_codigo_interno_sin_regla_de_patente(self):
        self.assertEqual(self.errores(identificacion="codigo", codigo="GH-30", anio=2020), {})

    # PRUEBA: comprueba que el JavaScript arma el modelo según la marca y la ayuda de la patente.
    def test_app_js_desplegables(self):
        js = (RAIZ / "core" / "static" / "core" / "app.js").read_text(encoding="utf-8")
        for clave in ('getElementById("catalogo-modelos")', "mostrarModelos", "ayuda-patente", "BCDFGHJKLPRSTVWXYZ"):
            self.assertIn(clave, js)


# ======================================================================
# v2.3 (segunda parte): ficha completa del contrato y «Dónde estuvo» en la hoja de vida.
# ¿POR QUÉ ASÍ? Se prueba lo que se ve (equipos, personas, OT) y también quién NO puede verlo: la ficha incluye costos y
# personas (solo Administrador) y el historial de contratos de un equipo no debe verlo el operador (RQ-04).
@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class PruebasFichaContratoYUbicaciones(DatosDemo):
    """v2.3: ficha del contrato al pincharlo en la lista y pestaña «Dónde estuvo» de cada equipo."""

    # PRUEBA: comprueba que la lista de contratos lleva a la ficha y ya no tiene los botones cortados a la derecha.
    def test_lista_de_contratos_lleva_a_la_ficha(self):
        contrato = Contrato.objects.get(denominacion="FAENA NORTE")
        r = self.entrar("admin").get(reverse("catalogo", args=["contratos"]))
        self.assertContains(r, reverse("contrato_detalle", args=[contrato.pk]))  # Enlace a la ficha
        self.assertNotContains(r, ">Desactivar<")  # Las acciones están en la ficha, no en la lista

    # PRUEBA: comprueba que la ficha muestra los equipos de hoy, las personas, el historial y las OT con costo.
    def test_ficha_del_contrato_completa(self):
        contrato = Contrato.objects.get(denominacion="FAENA NORTE")
        r = self.entrar("admin").get(reverse("contrato_detalle", args=[contrato.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertIn(self.camioneta, [a.activo for a in r.context["vigentes_hoy"]])  # CM-01 está hoy en FAENA NORTE
        self.assertContains(r, "Personas del contrato")
        self.assertContains(r, "Pedro Rojas")  # El operador de FAENA NORTE
        self.assertContains(r, "Historial de asignaciones")
        for o in contrato.ordenes.all():  # Todas las OT imputadas al contrato
            self.assertContains(r, o.numero)
        self.assertContains(r, "Editar")  # Acciones en la ficha
        self.assertContains(r, "Desactivar")

    # PRUEBA: comprueba que solo el Administrador abre la ficha (tiene costos y personas).
    def test_ficha_solo_administrador(self):
        contrato = Contrato.objects.get(denominacion="FAENA NORTE")
        for usuario in ("mantencion", "operador", "hseq", "bodega"):
            self.assertEqual(self.entrar(usuario).get(reverse("contrato_detalle", args=[contrato.pk])).status_code, 403, usuario)
        self.assertEqual(self.entrar("admin").get(reverse("contrato_detalle", args=[99999])).status_code, 404)

    # PRUEBA: comprueba que Desactivar desde la ficha vuelve a la ficha (y respeta la regla de asignaciones vigentes).
    def test_desactivar_desde_la_ficha_vuelve_a_la_ficha(self):
        contrato = Contrato.objects.get(denominacion="FAENA NORTE")  # Tiene asignaciones vigentes
        r = self.entrar("admin").post(reverse("catalogo_activar", args=["contratos", contrato.pk]), {"volver": "ficha"})
        self.assertRedirects(r, reverse("contrato_detalle", args=[contrato.pk]), fetch_redirect_response=False)
        contrato.refresh_from_db()
        self.assertTrue(contrato.activo)  # No se desactivó: tiene asignaciones vigentes

    # PRUEBA: comprueba que la hoja de vida muestra dónde estuvo el equipo (contratos con fechas).
    def test_donde_estuvo(self):
        r = self.entrar("mantencion").get(reverse("hoja_vida", args=[self.camioneta.pk]), {"tab": "ubicaciones"})
        self.assertEqual(r.context["tab"], "ubicaciones")
        self.assertContains(r, 'id="tabla-ubicaciones"')
        self.assertContains(r, "FAENA NORTE")
        self.assertContains(r, "Actual")  # La asignación de hoy aparece como actual

    # PRUEBA: comprueba que el operador NO ve a qué otros contratos fue el equipo, aunque escriba la pestaña a mano.
    def test_operador_no_ve_donde_estuvo(self):
        r = self.entrar("operador").get(reverse("hoja_vida", args=[self.camioneta.pk]), {"tab": "ubicaciones"})
        self.assertEqual(r.context["tab"], "lecturas")  # El servidor lo manda a Lecturas
        self.assertNotContains(r, "Dónde estuvo")
        self.assertNotContains(r, 'id="tabla-ubicaciones"')

    # PRUEBA: comprueba que las mantenciones de la hoja de vida muestran su fecha y el contrato donde estaba el equipo.
    def test_mantenciones_con_fecha_y_contrato(self):
        r = self.entrar("mantencion").get(reverse("hoja_vida", args=[self.camioneta.pk]), {"tab": "mantenciones"})
        for o in self.camioneta.ordenes.all():
            fecha = (o.fecha_inicio or timezone.localtime(o.creada).date()).strftime("%d-%m-%Y")
            self.assertContains(r, fecha)  # La fecha ya no queda vacía
        self.assertContains(r, "<th>Contrato</th>", html=False)


# ======================================================================
# v2.3 (tercera parte): cuadros de resumen de la flota en Equipos y en los paneles, por tipo de equipo.
# ¿POR QUÉ ASÍ? Se comparan los números de los cuadros con un conteo hecho por separado en la prueba: si alguien cambia la
# consulta y empieza a contar mal (ej. incluye los dados de baja), la prueba lo detecta.
@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class PruebasResumenFlota(DatosDemo):
    """v2.3: cuadros total / disponibles / asignados / mantención / detenidos / bloqueados, filtrables por tipo."""

    # Ayudante: cuenta 'a mano' lo que deberían mostrar los cuadros para un grupo de equipos.
    def esperado(self, qs):
        hoy = HOY()
        qs = qs.exclude(estado="baja")
        return {
            "total": qs.count(),
            "disponibles": qs.filter(estado="disponible").count(),
            "asignados": qs.filter(asignaciones__estado="vigente", asignaciones__desde__lte=hoy,
                                   asignaciones__hasta__gte=hoy).distinct().count(),
            "mantencion": qs.filter(estado="mantencion").count(),
            "detenidos": qs.filter(estado="detenido").count(),
            "bloqueados": qs.filter(estado="bloqueado").count(),
        }

    # PRUEBA: comprueba que la lista de equipos muestra los cuadros con los números correctos de toda la flota.
    def test_cuadros_en_equipos(self):
        r = self.entrar("admin").get(reverse("lista_activos"))
        self.assertContains(r, 'id="resumen-flota"')
        self.assertEqual(r.context["resumen"], self.esperado(Activo.objects.all()))

    # PRUEBA: comprueba que al elegir un tipo (Camioneta) los cuadros cuentan solo ese tipo.
    def test_cuadros_por_tipo(self):
        camioneta = tipo("Camioneta")
        r = self.entrar("admin").get(reverse("lista_activos"), {"tipo": camioneta.pk})
        self.assertEqual(r.context["resumen"], self.esperado(Activo.objects.filter(tipo=camioneta)))
        self.assertLess(r.context["resumen"]["total"], Activo.objects.exclude(estado="baja").count())  # No es toda la flota

    # PRUEBA: comprueba que el cuadro «Asignados» lleva a la lista de equipos asignados hoy.
    def test_cuadro_asignados_filtra_la_lista(self):
        r = self.entrar("admin").get(reverse("lista_activos"), {"asignados": "1"})
        codigos = {a.codigo for a in r.context["activos"]}
        self.assertEqual(len(codigos), r.context["resumen"]["asignados"])
        self.assertIn(self.camioneta.codigo, codigos)  # CM-01 está asignada hoy a FAENA NORTE

    # PRUEBA: comprueba que los dados de baja no se cuentan en la flota.
    def test_baja_no_cuenta(self):
        antes = self.entrar("admin").get(reverse("lista_activos")).context["resumen"]["total"]
        Activo.objects.filter(pk=self.camioneta2.pk).update(estado="baja")
        despues = self.entrar("admin").get(reverse("lista_activos")).context["resumen"]["total"]
        self.assertEqual(despues, antes - 1)

    # PRUEBA: comprueba que los paneles de Administrador y Mantenimiento muestran los cuadros y el selector de tipo.
    def test_cuadros_en_los_paneles(self):
        camioneta = tipo("Camioneta")
        for usuario in ("admin", "mantencion"):
            r = self.entrar(usuario).get(reverse("panel"), {"tipo": camioneta.pk})
            self.assertContains(r, 'id="resumen-flota"')
            self.assertContains(r, 'id="tipo-resumen"')
            self.assertEqual(r.context["resumen"], self.esperado(Activo.objects.filter(tipo=camioneta)), usuario)
        # Un tipo inventado en la dirección no rompe el panel: muestra toda la flota.
        r = self.entrar("admin").get(reverse("panel"), {"tipo": "abc"})
        self.assertEqual(r.context["resumen"], self.esperado(Activo.objects.all()))


class PruebasAvisosEntreUsuarios(DatosDemo):
    """v2.3: cualquier usuario escribe avisos a una persona, una faena o un rol; la falla avisa también a la faena."""

    # Crea un segundo operador en FAENA NORTE y uno en FAENA SUR para probar quién recibe y quién no.
    def setUp(self):
        super().setUp()
        operador = Group.objects.get(name="Operador")
        self.op_norte = User.objects.create_user("op_norte", first_name="Ana", last_name="Norte", email="an@siga-emse.test")
        self.op_sur = User.objects.create_user("op_sur", first_name="Luis", last_name="Sur", email="ls@siga-emse.test")
        for u, c in ((self.op_norte, self.norte), (self.op_sur, self.sur)):
            u.groups.set([operador])
            PerfilUsuario.objects.create(usuario=u).contratos.set([c])

    # Envía el formulario «Nuevo aviso» como 'quien' (con asunto y mensaje válidos salvo que se cambien).
    def enviar(self, quien, **datos):
        base = {"destino": "persona", "titulo": "Revisar neumático", "texto": "El neumático trasero está bajo."}
        return self.entrar(quien).post(reverse("crear_aviso"), {**base, **datos})

    # PRUEBA: todos los roles pueden abrir la página para escribir un aviso.
    def test_todos_los_roles_pueden_escribir(self):
        for usuario in ("operador", "mantencion", "bodega", "hseq", "admin"):
            self.assertEqual(self.entrar(usuario).get(reverse("crear_aviso")).status_code, 200, usuario)

    # PRUEBA: el operador escribe a una persona y el aviso queda con remitente y alcance «persona».
    def test_operador_escribe_a_una_persona(self):
        mantencion = User.objects.get(username="mantencion")
        r = self.enviar("operador", usuario=mantencion.pk)
        self.assertRedirects(r, reverse("avisos") + "?ver=enviados", fetch_redirect_response=False)
        aviso = mantencion.avisos.get(evento=9)
        self.assertEqual((aviso.remitente.username, aviso.alcance), ("operador", "persona"))
        self.assertContains(self.entrar("mantencion").get(reverse("avisos"), {"ver": "personales"}), "Revisar neumático")
        self.assertContains(self.entrar("operador").get(reverse("avisos"), {"ver": "enviados"}), "Revisar neumático")

    # PRUEBA: el operador NO puede escribir a un operador de otra faena, a otra faena ni a todo el rol Operador.
    def test_operador_no_escribe_fuera_de_su_faena(self):
        for datos in ({"usuario": self.op_sur.pk}, {"destino": "faena", "contrato": self.sur.pk},
                      {"destino": "rol", "rol": "Operador"}):
            r = self.enviar("operador", **datos)
            self.assertEqual(r.status_code, 200, datos)  # Vuelve al formulario con error
        self.assertFalse(Aviso.objects.filter(evento=9).exists())  # No se creó nada

    # PRUEBA: a la faena le llega a todos los del contrato (menos a quien escribe) y no a otras faenas.
    def test_aviso_a_la_faena(self):
        self.enviar("operador", destino="faena", contrato=self.norte.pk)
        self.assertTrue(self.op_norte.avisos.filter(evento=9, alcance="faena", contrato=self.norte).exists())
        self.assertFalse(self.op_sur.avisos.filter(evento=9).exists())
        self.assertFalse(User.objects.get(username="operador").avisos.filter(evento=9).exists())  # No a sí mismo

    # PRUEBA: Mantenimiento puede escribir a todo un rol y a cualquier faena.
    def test_mantenimiento_escribe_a_un_rol_y_a_otra_faena(self):
        self.enviar("mantencion", destino="rol", rol="Operador")
        self.assertEqual(Aviso.objects.filter(evento=9, alcance="rol", rol_destino="Operador").count(), 3)
        self.enviar("mantencion", destino="faena", contrato=self.sur.pk, titulo="Corte de agua")
        self.assertTrue(self.op_sur.avisos.filter(titulo="Corte de agua").exists())

    # PRUEBA: falta el desplegable del destino, asunto sin letras o destino sin personas: error y no se envía.
    def test_errores_del_formulario(self):
        vacia = Contrato.objects.create(numero="CT-9999", denominacion="FAENA VACÍA")
        for datos in ({}, {"usuario": self.op_norte.pk, "titulo": "123"},
                      {"destino": "faena", "contrato": vacia.pk}):
            self.assertEqual(self.enviar("admin", **datos).status_code, 200, datos)
        self.assertFalse(Aviso.objects.filter(evento=9).exists())

    # PRUEBA: un reporte CON falla avisa a Mantenimiento y a la faena (menos a quien reporta); sin falla, a nadie.
    def test_falla_avisa_a_mantenimiento_y_a_la_faena(self):
        self.entrar("operador").post(reverse("reporte_entrega"), {
            "activo": self.camioneta.pk, "valor": 9700, "condicion": "operativo", "uuid_envio": str(uuid.uuid4())})
        self.assertFalse(Aviso.objects.filter(evento=2).exists())  # Entrega normal: sin avisos
        self.entrar("operador").post(reverse("reporte_entrega"), {
            "activo": self.camioneta.pk, "valor": 9800, "condicion": "falla", "observaciones": "Fuga de aceite",
            "uuid_envio": str(uuid.uuid4())})
        self.assertTrue(User.objects.get(username="mantencion").avisos.filter(evento=2, alcance="rol").exists())
        aviso = self.op_norte.avisos.get(evento=2)
        self.assertEqual((aviso.alcance, aviso.contrato), ("faena", self.norte))
        self.assertEqual(aviso.url, reverse("hoja_vida", args=[self.camioneta.pk]))  # El operador no abre OT
        self.assertFalse(self.op_sur.avisos.filter(evento=2).exists())  # Otra faena: no
        self.assertFalse(User.objects.get(username="operador").avisos.filter(evento=2).exists())  # Quien reporta: no

    # PRUEBA: al elegir el equipo en el reporte se ve su estado (Disponible / En mantención...).
    def test_reporte_muestra_el_estado_del_equipo(self):
        r = self.entrar("operador").get(reverse("reporte_entrega"))
        self.assertContains(r, f"{self.camioneta} — {self.camioneta.get_estado_display()}")

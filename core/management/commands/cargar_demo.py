"""Crea roles, una cuenta por rol y datos de ejemplo FICTICIOS:  python manage.py cargar_demo

Todo es inventado: RUT sintéticos (dígito verificador válido), códigos de equipo inventados, correos
@siga-emse.test y documentos PDF de ejemplo.
"""
from datetime import timedelta  # Diferencias de días

from django.contrib.auth.hashers import make_password  # Encripta la contraseña
from django.contrib.auth.models import Group, User  # Roles y cuentas
from django.core.management.base import BaseCommand  # Base de los comandos manage.py
from django.db import transaction  # Todo o nada
from django.utils import timezone  # Fecha de hoy en Chile

# Ayudantes para crear datos ficticios
from core.management.demo_util import crear_roles, crear_tipos, documentos_al_dia, foto_ficticia, pdf_ficticio
# Tablas que se llenan
from core.models import Activo, Asignacion, Contrato, DocumentoEquipo, ItemOT, Lectura, OrdenTrabajo, PerfilUsuario

CLAVE = "siga1234"  # Clave de las cuentas de prueba (solo demo; se cambia en producción)

# Una cuenta por rol: usuario, nombre, apellido, rol, RUT ficticio
USUARIOS = [
    # usuario, nombre, apellido, rol, RUT sintético
    ("operador", "Pedro", "Rojas", "Operador", "11111111-1"),
    ("mantencion", "Juan", "Pérez", "Mantenimiento", "22222222-2"),
    ("bodega", "Ana", "Muñoz", "Bodega", "33333333-3"),
    ("hseq", "Carla", "Vidal", "HSEQ", "44444444-4"),
    ("admin", "María", "Soto", "Administrador", "55555555-5"),
]


# ¿POR QUÉ ASÍ? Los datos de demostración se cargan con un COMANDO de Django (python manage.py cargar_demo) y no con
# un archivo SQL o un fixture JSON: el comando usa los mismos modelos y reglas que la aplicación (hash de clave, RUT
# válido, estados calculados), así los datos de ejemplo nunca quedan 'imposibles'.
class Command(BaseCommand):  # Comando 'python manage.py cargar_demo'
    help = "Carga roles, una cuenta por rol y datos de ejemplo ficticios de SIGA EMSE"  # Texto de --help

    # ¿POR QUÉ ASÍ? @transaction.atomic: o se carga TODO o nada; si algo falla a la mitad, la base no queda con datos
    # a medias. get_or_create hace que el comando se pueda correr varias veces sin duplicar cuentas (idempotente).
    @transaction.atomic
    def handle(self, *args, **opts):  # Lo que hace el comando
        crear_roles()  # Crea los 5 roles con sus permisos
        tipos, _ = crear_tipos()  # Crea tipos de equipo y de documento

        usuarios = {}  # Cuentas creadas
        for username, nombre, apellido, rol, rut in USUARIOS:  # Por cada cuenta...
            # ...la busca o la crea
            u, creado = User.objects.get_or_create(
                username=username,
                defaults={"first_name": nombre, "last_name": apellido, "email": f"{username}@siga-emse.test"},
            )
            if creado:  # Si es nueva...
                u.password = make_password(CLAVE)  # carga inicial: no es un «cambio de contraseña»
            u.is_staff = u.is_superuser = rol == "Administrador"  # Administrador = acceso al admin técnico
            u.save()  # Guarda
            u.groups.set([Group.objects.get(name=rol)])  # Su rol
            PerfilUsuario.objects.update_or_create(usuario=u, defaults={"rut": rut})  # Su RUT
            usuarios[username] = u  # La recuerda

        # Contrato ficticio 1
        norte, _ = Contrato.objects.get_or_create(numero="CT-1001", defaults={"denominacion": "FAENA NORTE"})
        # Contrato ficticio 2
        sur, _ = Contrato.objects.get_or_create(numero="CT-1002", defaults={"denominacion": "FAENA SUR"})
        usuarios["operador"].perfil.contratos.set([norte])  # El operador trabaja en Faena Norte

        if Activo.objects.filter(codigo="CM-01").exists():  # Si ya se cargaron antes...
            # ...avisa
            self.stdout.write(self.style.WARNING("Los datos de ejemplo ya estaban cargados; solo se actualizaron roles y usuarios."))
            return  # ...y no duplica

        hoy = timezone.localdate()  # Hoy
        admin, hseq = usuarios["admin"], usuarios["hseq"]  # Cuentas que suben y aprueban documentos
        # Equipos: código, nombre, tipo, unidad, lectura, intervalo, aviso, última mantención, marca, modelo, año
        datos = [
            # codigo, nombre, tipo, unidad, lectura, intervalo, aviso, ultima, marca, modelo, año
            ("CM-01", "Camioneta", "Camioneta", "km", 9620, 10000, 9500, 0, "Marca Demo", "Pick-up 4x4", 2021),
            ("CM-02", "Camioneta", "Camioneta", "km", 24300, 10000, 9500, 20000, "Marca Demo", "Pick-up 4x2", 2019),
            ("GR-01", "Grúa horquilla", "Grúa horquilla", "h", 480, 250, 200, 250, "Grúas Ficticias", "GH-30", 2016),
            ("GR-03", "Grúa horquilla", "Grúa horquilla", "h", 214, 250, 200, 0, "Grúas Ficticias", "GH-25", 2018),
            ("CT-02", "Camión tolva", "Camión", "km", 61200, 10000, 9500, 60000, "Camiones Demo", "T-1720", 2015),
            ("CT-07", "Camión tolva", "Camión", "km", 39700, 10000, 9500, 30000, "Camiones Demo", "T-1726", 2020),
        ]
        activos = {}  # Equipos creados
        for c, n, t, u, l, i, a, ult, marca, modelo, anio in datos:  # Por cada equipo...
            # ...lo arma
            activo = Activo(codigo=c, nombre=n, tipo=tipos[t], unidad=u, lectura_actual=l, intervalo=i, umbral_aviso=a,
                            ultima_mantencion_en=ult, marca=marca, modelo=modelo, anio=anio, version_manual="v2")
            activo.foto.save(f"{c}.png", foto_ficticia(), save=False)  # Foto ficticia
            activo.manual.save(f"manual-{c}.pdf", pdf_ficticio(f"Manual {c}"), save=False)  # Manual ficticio
            activo.save()  # Guarda
            activos[c] = activo  # Lo recuerda

        # Documentos: todos al día salvo tres casos para la demostración
        documentos_al_dia(activos["CM-01"], admin, hseq)
        documentos_al_dia(activos["CM-02"], admin, hseq, excepto=["SOAP"])  # CM-02 sin SOAP (para mostrar el bloqueo)
        documentos_al_dia(activos["GR-01"], admin, hseq)  # Documentos al día
        documentos_al_dia(activos["GR-03"], admin, hseq)  # Documentos al día
        documentos_al_dia(activos["CT-02"], admin, hseq)  # Documentos al día
        documentos_al_dia(activos["CT-07"], admin, hseq, excepto=["Revisión técnica"])  # CT-07 sin revisión técnica
        soap = activos["CM-02"].tipo.documentos_exigidos.get(nombre="SOAP")  # Tipo SOAP
        rt = activos["CT-07"].tipo.documentos_exigidos.get(nombre="Revisión técnica")  # Tipo revisión técnica
        # 1) SOAP de CM-02 vence en 20 días (aviso de 30 días a administración y HSEQ)
        d = DocumentoEquipo(activo=activos["CM-02"], tipo=soap, fecha_emision=hoy - timedelta(days=345),
                            fecha_vencimiento=hoy + timedelta(days=20), estado="aprobado", motivo="Vigente.",
                            subido_por=admin, revisado_por=hseq, revisado_en=timezone.now())
        d.archivo.save("CM-02-soap.pdf", pdf_ficticio("SOAP CM-02"), save=False)  # Archivo ficticio
        d.save()  # Guarda
        # 2) Revisión técnica de CT-07 vencida: el equipo queda bloqueado por documentación
        d = DocumentoEquipo(activo=activos["CT-07"], tipo=rt, fecha_emision=hoy - timedelta(days=368),
                            fecha_vencimiento=hoy - timedelta(days=3), estado="aprobado", motivo="Vigente al revisar.",
                            subido_por=admin, revisado_por=hseq, revisado_en=timezone.now() - timedelta(days=360))
        d.archivo.save("CT-07-rt-vencida.pdf", pdf_ficticio("RT CT-07 2025"), save=False)  # Archivo ficticio
        d.save()  # Guarda
        # 3) Revisión técnica nueva de CT-07, subida y pendiente de revisión por HSEQ
        d = DocumentoEquipo(activo=activos["CT-07"], tipo=rt, fecha_emision=hoy - timedelta(days=1),
                            fecha_vencimiento=hoy + timedelta(days=364), subido_por=admin)
        d.archivo.save("CT-07-rt-nueva.pdf", pdf_ficticio("RT CT-07 2026"), save=False)  # Archivo ficticio
        d.save()  # Guarda

        # Asignaciones vigentes (antes de abrir las OT de la demo)
        for codigo, contrato, desde, hasta in [
            ("CM-01", norte, -30, 60), ("GR-03", norte, -30, 60), ("GR-01", norte, -60, 30), ("CM-02", sur, -15, 45),
        ]:
            # Asignación al contrato
            Asignacion.objects.create(activo=activos[codigo], contrato=contrato, desde=hoy + timedelta(days=desde),
                                      hasta=hoy + timedelta(days=hasta), creada_por=admin)
            activos[codigo].contrato = contrato  # Contrato actual del equipo
            activos[codigo].save(update_fields=["contrato"])  # Guarda solo ese campo
        activos["CT-02"].contrato = sur  # CT-02 en Faena Sur
        activos["CT-02"].save(update_fields=["contrato"])  # Guarda

        juan, ana = usuarios["mantencion"], usuarios["bodega"]  # Cuentas de mantenimiento y bodega
        # OT de ejemplo abierta
        ot = OrdenTrabajo.objects.create(
            activo=activos["GR-01"], tipo="correctiva", estado="ejecucion", responsable=juan, costo_estimado=200000,
            fecha_inicio=hoy - timedelta(days=2), diagnostico="Fuga en cilindro hidráulico de pluma.",
            trabajos_realizados="Cambio de sellos.", modificada_por=juan,
        )
        # Repuesto de ejemplo
        ItemOT.objects.create(orden=ot, categoria="repuestos", descripcion="Kit de sellos", proveedor="Proveedor A", cantidad="1",
                              costo_previsto=120000, costo_real=128500, estado="recibido")
        # Material de ejemplo
        ItemOT.objects.create(orden=ot, categoria="materiales", descripcion="Aceite hidráulico", proveedor="Bodega", cantidad="20 L",
                              costo_previsto=60000, estado="solicitado")

        # Segunda OT de ejemplo
        ot2 = OrdenTrabajo.objects.create(
            activo=activos["CT-02"], tipo="correctiva", estado="espera", responsable=juan, costo_estimado=350000,
            fecha_inicio=hoy - timedelta(days=5), diagnostico="Falla en bomba de agua.", modificada_por=ana,
        )
        # Repuesto de ejemplo
        ItemOT.objects.create(orden=ot2, categoria="repuestos", descripcion="Bomba de agua", proveedor="Proveedor B", cantidad="1",
                              costo_previsto=310000, estado="solicitado")

        # OT cerradas de meses anteriores (para indicadores)
        for codigo, dias, tipo, trabajo, costo, dur in [
            ("GR-03", 45, "preventiva", "Mantención 250 h", 245000, 1),
            ("GR-03", 130, "correctiva", "Cambio de bomba", 610000, 6),
            ("CM-01", 60, "correctiva", "Cambio de neumático", 95000, 1),
        ]:
            # Crea la OT
            o = OrdenTrabajo.objects.create(
                activo=activos[codigo], tipo=tipo, estado="cerrada", responsable=juan, costo_estimado=round(costo * 1.12),
                fecha_inicio=hoy - timedelta(days=dias), fecha_termino=hoy - timedelta(days=dias - dur),
                diagnostico=trabajo, trabajos_realizados=trabajo, modificada_por=juan, contrato=norte,
            )
            OrdenTrabajo.objects.filter(pk=o.pk).update(creada=o.creada - timedelta(days=dias))  # Cambia su fecha al pasado
            # Ítem con costo
            ItemOT.objects.create(orden=o, categoria="terceros", descripcion=trabajo, proveedor="Taller", costo_previsto=costo,
                                  costo_real=costo, estado="consumido")

        # Lectura de ejemplo
        Lectura.objects.create(activo=activos["CM-01"], valor=9410, autor=usuarios["operador"],
                               fecha=timezone.now() - timedelta(days=1))
        # Lectura más reciente
        Lectura.objects.create(activo=activos["CM-01"], valor=9620, autor=usuarios["operador"],
                               condicion="observaciones", observaciones="Ruido leve en frenos.",
                               fecha=timezone.now() - timedelta(hours=20))

        for activo in activos.values():  # Por cada equipo...
            activo.recalcular_estado()  # ...calcula su estado

        # Mensaje final en verde
        self.stdout.write(self.style.SUCCESS(
            f"Datos ficticios cargados. Cuentas: operador, mantencion, bodega, hseq, admin (clave: {CLAVE})"
        ))

"""Carga una flota de ejemplo con la ESTRUCTURA de la de EMSE (10 contratos, 27 equipos, mismos tipos y
proporciones), pero con datos FICTICIOS: códigos internos inventados (EMS-001 a EMS-027) y números de
contrato inventados. La pauta del curso exige no usar patentes ni datos reales.

    python manage.py cargar_flota_emse

Pauta preventiva inicial según la entrevista del 03-09-2026: vehículos 10.000 km (aviso 9.500 km);
grúas 250 h (aviso 200 h).
"""
from datetime import timedelta  # Diferencias de días

from django.contrib.auth.hashers import make_password  # Encripta la contraseña
from django.contrib.auth.models import Group, User  # Roles y cuentas
from django.core.management.base import BaseCommand  # Base de los comandos
from django.db import transaction  # Todo o nada
from django.utils import timezone  # Fecha de hoy

from core.management.demo_util import crear_roles, crear_tipos, documentos_al_dia  # Ayudantes de datos ficticios
from core.models import Activo, Asignacion, Contrato, PerfilUsuario  # Tablas que se llenan

# Contratos ficticios con la estructura real
CONTRATOS = [
    ("CT-2001", "BOCATOMA"), ("CT-2002", "MANIOBRAS"), ("CT-2003", "DAO LINARES"), ("CT-2004", "DAO SF"),
    ("CT-2005", "DAO MAIPU"), ("CT-2006", "ABASTECIMIENTO"), ("CT-2007", "LICITACIONES"), ("CT-2008", "GERENCIA"),
    ("CT-2009", "COGENERADORA"), ("CT-2010", "REMODELACION SALA LINARES"),
]

# tipo, marca, modelo, año, combustible, contrato
FLOTA = [
    ("Camioneta", "CHANGAN", "MS 201 D/C PICK UP 1.2", 2021, "GASOLINA 93", "BOCATOMA"),
    ("Camioneta", "CHANGAN", "MS 201 D/C PICK UP 1.2", 2016, "GASOLINA 93", "BOCATOMA"),
    ("Camioneta", "HYUNDAI", "PORTER D/C CRDI 2.5", 2016, "DIESEL", "BOCATOMA"),
    ("Camioneta", "HYUNDAI", "PORTER D/C CRDI 2.5", 2023, "DIESEL", "BOCATOMA"),
    ("Bus", "MARCO POLO", "LO 916 48", 2018, "DIESEL", "BOCATOMA"),
    ("Camión pluma", "MERCEDES BENZ", "MB 1720", 2006, "DIESEL", "BOCATOMA"),
    ("Camión pluma", "MERCEDES BENZ", "ATEGO 1726 48", 2022, "DIESEL", "BOCATOMA"),
    ("Camión de vacío", "SCANIA", "PG 340", 2012, "DIESEL", "BOCATOMA"),
    ("Camión de vacío", "SCANIA", "P380", 2020, "DIESEL", "BOCATOMA"),
    ("Camión de vacío", "VOLVO", "FM 440", 2014, "DIESEL", "BOCATOMA"),
    ("Grúa horquilla", "HYSTER", "HE OXT-BT", 2016, "GASOLINA 93/GAS", "BOCATOMA"),
    ("Camioneta", "HYUNDAI", "PORTER D/C CRDI 2.5", 2012, "DIESEL", "MANIOBRAS"),
    ("Camioneta", "HYUNDAI", "PORTER D/C CRDI 2.5", 2022, "DIESEL", "MANIOBRAS"),
    ("Minibús", "HYUNDAI", "STARIA US4 MB 2.2", 2023, "DIESEL", "MANIOBRAS"),
    ("Grúa", "XCMG", "QY75KN", 2016, "DIESEL", "MANIOBRAS"),
    ("Grúa", "TEREX", "DEMAG AC-30", 2016, "DIESEL", "MANIOBRAS"),
    ("Grúa", "BRODERSON", "IC-20 1J 4X4", 2012, "DIESEL", "MANIOBRAS"),
    ("Grúa", "BRODERSON", "IC-80 3H", 2011, "DIESEL", "MANIOBRAS"),
    ("Grúa", "LIEBHERR", "L-TM 1060-2", 2000, "DIESEL", "MANIOBRAS"),
    ("Camioneta", "CHANGAN", "MS 201 D/C PICK UP 1.2", 2017, "GASOLINA 93", "DAO LINARES"),
    ("Camioneta", "CHANGAN", "MS 201 D/C PICK UP 1.2", 2016, "GASOLINA 93", "DAO SF"),
    ("Camioneta", "CHANGAN", "MS 201 D/C PICK UP 1.2", 2020, "GASOLINA 93", "DAO MAIPU"),
    ("Grúa horquilla", "KOMATSU", "FG 30T-17", 2015, "GAS", "DAO MAIPU"),
    ("Camioneta", "CHEVROLET", "COLORADO D/C 4X4 2.8 AT", 2019, "DIESEL", "GERENCIA"),
    ("Camioneta", "NISSAN", "NAVARA NP-300 2.3", 2020, "DIESEL", "LICITACIONES"),
    ("Camioneta", "HYUNDAI", "PORTER D/C CRDI 2.5", 2017, "DIESEL", "ABASTECIMIENTO"),
    ("Camioneta", "CHANGAN", "MS 201 D/C PICK UP 1.2", 2016, "GASOLINA 93", "REMODELACION SALA LINARES"),
]


# ¿POR QUÉ ASÍ? Función pequeña para que todos los códigos ficticios sigan el mismo formato (EMS-001): {i:03d} rellena
# con ceros para que se ordenen bien alfabéticamente.
def codigo(i):  # Código del equipo
    return f"EMS-{i:03d}"  # EMS-001, EMS-002...


# ¿POR QUÉ ASÍ? Comando aparte de cargar_demo para tener una flota con la ESTRUCTURA real de EMSE (10 contratos, 27
# equipos) pero con datos ficticios: sirve para la demostración y las pruebas de carga sin exponer datos reales de la
# empresa.
class Command(BaseCommand):  # Comando 'python manage.py cargar_flota_emse'
    help = "Carga 10 contratos y 27 equipos ficticios con la estructura de la flota de EMSE"  # Texto de --help

    # ¿POR QUÉ ASÍ? Transacción atómica y update_or_create: se puede ejecutar de nuevo sin duplicar. Exige que exista
    # un administrador (lo crea cargar_demo) y lo avisa con un mensaje claro en vez de fallar con un error técnico.
    @transaction.atomic
    def handle(self, *args, **opts):  # Lo que hace
        crear_roles()  # Roles
        tipos, _ = crear_tipos()  # Tipos
        admin = User.objects.filter(is_superuser=True).first()  # Administrador (lo crea cargar_demo)
        hseq = User.objects.filter(groups__name="HSEQ").first() or admin  # HSEQ (o el admin)
        if admin is None:  # Si no hay administrador...
            self.stderr.write("Primero ejecute: python manage.py cargar_demo")  # ...pide correr primero cargar_demo
            return  # Termina
        contratos = {}  # Contratos creados
        for numero, nombre in CONTRATOS:  # Por cada contrato...
            # ...lo crea o actualiza
            contratos[nombre], _ = Contrato.objects.update_or_create(numero=numero, defaults={"denominacion": nombre})

        hoy = timezone.localdate()  # Hoy
        creados = 0  # Contador
        # Por cada equipo de la flota...
        for i, (tipo, marca, modelo, anio, combustible, contrato) in enumerate(FLOTA, start=1):
            es_grua = tipo.startswith("Grúa")  # ¿Es grúa? (se mide en horas)
            # ...lo crea o actualiza
            activo, nuevo = Activo.objects.update_or_create(
                codigo=codigo(i),
                defaults=dict(
                    nombre=tipo, tipo=tipos[tipo], marca=marca, modelo=modelo, anio=anio, combustible=combustible,
                    contrato=contratos[contrato], faena=contrato.title(), unidad="h" if es_grua else "km",
                    intervalo=250 if es_grua else 10000, umbral_aviso=200 if es_grua else 9500,
                ),
            )
            if nuevo:  # Si es nuevo...
                creados += 1  # ...cuenta
                documentos_al_dia(activo, admin, hseq, vence_en_dias=300)  # Documentos al día
                # Asignación a su contrato
                Asignacion.objects.create(activo=activo, contrato=contratos[contrato], desde=hoy - timedelta(days=30),
                                          hasta=hoy + timedelta(days=150), creada_por=admin)
            activo.recalcular_estado()  # Calcula su estado

        grupo = Group.objects.get(name="Operador")  # Rol Operador
        # Operador de ejemplo
        u, nuevo_u = User.objects.get_or_create(
            username="operador_maniobras",
            defaults={"first_name": "Luis", "last_name": "Contreras", "email": "operador_maniobras@siga-emse.test"},
        )
        if nuevo_u:  # Si es nuevo...
            u.password = make_password("siga1234")  # Clave de demo
            u.save()  # Guarda
        u.groups.set([grupo])  # Rol
        perfil, _ = PerfilUsuario.objects.update_or_create(usuario=u, defaults={"rut": "66666666-6"})  # RUT ficticio
        perfil.contratos.set([contratos["MANIOBRAS"]])  # Su contrato
        # Mensaje final
        self.stdout.write(self.style.SUCCESS(
            f"{len(CONTRATOS)} contratos y {len(FLOTA)} equipos ficticios cargados ({creados} nuevos). "
            "Usuario operador_maniobras (clave siga1234) asignado a MANIOBRAS."
        ))

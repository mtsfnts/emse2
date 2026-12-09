"""Tareas programadas de SIGA EMSE. Ejecutar cada 15 minutos (cron, Programador de tareas o el servicio de
despliegue):

    python manage.py tareas_programadas
    python manage.py tareas_programadas --ahora "2026-11-26 20:30"   # simula una hora de Chile (demostración)

Hace tres cosas: (1) bloquea equipos con documentos vencidos, suspende sus asignaciones y avisa los documentos
que vencen en 30 días (RQ-11, RQ-12); (2) después de la hora de corte, avisa los equipos asignados sin reporte
de entrega (RQ-18); (3) avisa los equipos que llegaron al umbral preventivo (RQ-19).
"""
from datetime import datetime  # Para leer la fecha/hora simulada

# BaseCommand: base de los comandos 'python manage.py ...'; CommandError: error con mensaje
from django.core.management.base import BaseCommand, CommandError

from core import servicios  # Las reglas de negocio (Facade)


# ¿POR QUÉ ASÍ? Comando de Django que llama el cron cada 15 minutos: no necesita un servidor extra (Celery/Redis).
# 15 min es suficiente para avisos de documentos y umbrales, que no requieren reacción al segundo.
class Command(BaseCommand):
    # Texto que aparece con --help
    help = "Revisa vencimientos de documentos, hora de corte y umbrales preventivos, y envía los avisos"

    # ¿POR QUÉ ASÍ? La opción --ahora permite simular una fecha y hora (ej. '2026-11-26 20:30') para demostrar la hora
    # de corte o un vencimiento sin esperar a que llegue ese momento.
    def add_arguments(self, parser):  # Opciones que acepta el comando
        # --ahora permite simular otra fecha (útil para probar y para la demostración)
        parser.add_argument("--ahora", help="Fecha y hora de Chile a simular, formato 'AAAA-MM-DD HH:MM'")

    # ¿POR QUÉ ASÍ? Las reglas viven en servicios.tareas_programadas(); el comando solo lee la opción, llama al
    # servicio y muestra el resumen. Se ejecuta cada 15 minutos con el programador del sistema (cron o Programador de
    # tareas de Windows): más simple que instalar Celery y Redis para un prototipo con SQLite.
    def handle(self, *args, **opts):  # Lo que hace el comando
        ahora = None  # Por defecto, la hora real
        if opts.get("ahora"):  # Si se pidió simular una fecha...
            try:  # ...intenta leerla
                # Texto -> fecha con zona horaria de Chile
                ahora = datetime.strptime(opts["ahora"], "%Y-%m-%d %H:%M").replace(tzinfo=servicios.zona_chile())
            except ValueError:
                # Formato incorrecto: error con ejemplo
                raise CommandError("Use el formato 'AAAA-MM-DD HH:MM', por ejemplo '2026-11-26 20:30'.")
        r = servicios.tareas_programadas(ahora)  # Ejecuta todas las revisiones
        d = r["documentos"]  # Resultados de la revisión de documentos
        # Muestra en verde el resumen
        self.stdout.write(self.style.SUCCESS(
            f"Equipos bloqueados: {len(d['bloqueados'])} · documentos vencidos avisados: {len(d['vencidos'])} · "
            f"por vencer avisados: {len(d['por_vencer'])} · equipos sin reporte avisados: {len(r['sin_reporte'])} · "
            f"umbrales avisados: {len(r['umbrales'])}"
        ))

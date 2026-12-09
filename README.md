# SIGA EMSE

Sistema de gestión de activos y mantenimiento para EMSE S.A.: hoja de vida de cada equipo, documentos con
control HSEQ, asignación a contratos, reporte de entrega desde el teléfono, órdenes de trabajo (OT) con costos
por contrato, avisos en la plataforma y por correo.

Tecnología (definida en los informes): Python 3.12+, Django 6.1 y SQLite.

---

## 1. Puesta en marcha desde un clon limpio

Requisitos: **Python 3.12 o superior** (`python3 --version`) y, para ver los correos, **Mailpit** (paso 2).

### macOS / Linux

```bash
git clone <URL-del-repositorio> siga-emse
cd siga-emse
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py cargar_demo          # roles, una cuenta por rol y datos ficticios
python manage.py cargar_flota_emse    # 10 contratos y 27 equipos ficticios con la estructura de la flota EMSE
python manage.py runserver            # http://127.0.0.1:8000
```

### Windows (PowerShell)

```powershell
git clone <URL-del-repositorio> siga-emse
cd siga-emse
py -3.12 -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python manage.py migrate
python manage.py cargar_demo
python manage.py cargar_flota_emse
python manage.py runserver
```

> Si `pip install` dice *No matching distribution found for Django==6.1.1*, su Python es anterior a 3.12.

## 2. Buzón de correo de pruebas (Mailpit)

En el avance los correos llegan a un buzón local. Instale y abra Mailpit en otra terminal:

| Sistema | Instalar | Ejecutar |
|---|---|---|
| macOS | `brew install mailpit` | `mailpit` |
| Windows | descargar desde https://github.com/axllent/mailpit/releases | `mailpit.exe` |
| Docker | — | `docker run -p 8025:8025 -p 1025:1025 axllent/mailpit` |

Los correos se ven en **http://localhost:8025**. Si Mailpit no está abierto, el sistema sigue funcionando y
el aviso queda igual dentro de la plataforma (menú **Avisos**).

## 3. Tareas programadas

Vencimientos de documentos (bloqueo y aviso a 30 días), hora de corte del reporte de entrega y umbrales
preventivos se revisan con:

```bash
python manage.py tareas_programadas
python manage.py tareas_programadas --ahora "2026-11-26 20:30"   # simula una hora de Chile (para la demostración)
```

En un servidor se programa cada 15 minutos. Ejemplo con cron:
`*/15 * * * * cd /ruta/siga-emse && venv/bin/python manage.py tareas_programadas`

## 4. Cuentas de demostración (clave `siga1234`)

Todos los datos son ficticios: RUT sintéticos, códigos de equipo inventados y correos `@siga-emse.test`.

| Usuario | Rol | Qué ve |
|---|---|---|
| `operador` | Operador (FAENA NORTE) | Su jornada, el reporte de entrega y solo los equipos asignados a su contrato. Nunca costos. |
| `operador_maniobras` | Operador (MANIOBRAS) | Lo mismo, con los 8 equipos de MANIOBRAS (lo crea `cargar_flota_emse`). |
| `mantencion` | Mantenimiento | Alertas preventivas, OT propias, reportes con fallas. Es el único rol que cierra OT. |
| `bodega` | Bodega | Ítems solicitados y costos reales por completar. No cierra OT. |
| `hseq` | HSEQ | Documentos por revisar, por vencer y vencidos; aprueba, observa o rechaza con motivo. |
| `admin` | Administración | Cuentas, contratos, tipos de equipo y documento, equipos, documentos, asignaciones, aprobación de costos. |

### Ingreso y configuración (sin administrador de Django)

- **Una sola puerta de entrada**: todo el personal, incluida administración, ingresa por `http://127.0.0.1:8000/login/`.
  Si alguien abre `/admin/`, se le envía a esa misma pantalla de inicio de sesión (nunca ve el login de Django).
- **Todo se configura dentro de SIGA**, menú *Configuración* (solo rol Administrador): usuarios y roles, registrar y
  editar equipos, contratos, tipos de equipo y tipos de documento (crear, editar, desactivar y reactivar; nada se
  borra) y *Auditoría* (filtros por usuario, operación y fechas; descarga para Excel).
- **Ayuda en pantalla**: menú *Ayuda: ¿cómo se usa?*, con los pasos de cada rol y el significado de cada estado.
- `/admin/` queda solo como herramienta técnica de soporte para cuentas de administración.

## 5. Pruebas

```bash
python manage.py test core                            # suite completa
coverage run manage.py test core && coverage report   # con cobertura
```

La suite corre sola en cada push con GitHub Actions (`.github/workflows/pruebas.yml`).
Cada clase de `core/tests.py` indica el requerimiento (RQ/RN) y el indicador de la pauta que verifica.

## 6. Configuración

Toda la configuración está en `.env` (que no se sube al repositorio; vea `.env.example`):

| Variable | Para qué |
|---|---|
| `DJANGO_DEBUG` | `1` en desarrollo, `0` en producción |
| `DJANGO_SECRET_KEY` | Obligatoria con `DJANGO_DEBUG=0` |
| `DJANGO_ALLOWED_HOSTS`, `SITE_URL` | Dominio del sitio y base de los enlaces de los correos |
| `HORA_CORTE` | Hora de corte del reporte de entrega, hora de Chile (por defecto 20:00) |
| `DIAS_AVISO_DOCUMENTO` | Anticipación del aviso de vencimiento (por defecto 30) |
| `SESION_INACTIVIDAD_MINUTOS` | Cierre de sesión por inactividad (por defecto 30) |
| `ARCHIVO_ENLACE_SEGUNDOS` | Duración de los enlaces a fotos y documentos (por defecto 600) |
| `EMAIL_*`, `CORREO_REMITENTE` | Servidor de correo (Mailpit en el avance) |

Producción: `DJANGO_DEBUG=0`, clave propia, HTTPS y `python manage.py check --deploy`.

## 7. Decisiones técnicas principales

- **Reglas en el servidor**: cada vista exige permiso y, para el operador, filtra por las asignaciones vigentes de
  sus contratos. La API (`/api/...`) aplica las mismas reglas y no entrega costos a quien no los ve en pantalla.
- **Sin solapes aunque lleguen juntas**: la base de datos rechaza dos asignaciones vigentes solapadas del mismo
  equipo (trigger en SQLite, migración 0007), y dos OT preventivas abiertas del mismo equipo (índice único parcial).
- **Archivos privados**: fotos, evidencias y documentos se guardan en `media/` (fuera de `static/`) y solo se
  abren con un enlace firmado, personal y que vence; al abrirlo se vuelve a autorizar contra el objeto.
- **Costos honestos**: si falta un costo real el total aparece *Incompleto*; T5 = 12 % de T1 a T4; el costo se
  imputa al contrato que tenía el equipo al abrir la OT.
- **Hora de Chile**: `America/Santiago` con `zoneinfo`/`tzdata`; la hora de corte y los vencimientos se calculan
  con la fecha chilena, incluido el cambio de horario.
- **Contraseñas**: Argon2id, mínimo 8 caracteres, rechazo de contraseñas comunes, bloqueo tras 5 intentos y
  cierre de sesión tras 30 minutos sin actividad.

## 8. Documentación de Ingeniería de Software

- **Arquitectura**: cliente-servidor; el servidor es un monolito Django en capas (presentación `forms.py` y
  `templates/` → control `views.py` → negocio `servicios.py` → datos `models.py` sobre SQLite). Cada archivo
  explica al inicio su capa, el patrón que aplica y qué prueba lo verifica.
- **Patrones**: Proxy (`archivos.py` + `views.archivo_privado`), Observer (señal `lectura_registrada` y avisos de cuenta en `signals.py`), Repository
  (QuerySets en `models.py`), Decorator (`@permission_required`, `solo_roles`), Facade (`servicios.py`).
- **Pruebas**: niveles, técnicas (caja negra, blanca y gris) y tipos al inicio de `core/tests.py`.
- **Versiones y cambios**: `CHANGELOG.md` (v1.0 a v2.2, defectos por severidad y solicitudes de cambio CR-001 a CR-004).
- **Validación de entradas (v2.2)**: reglas comunes en `core/validadores.py` (nombres, textos, códigos, costos,
  lecturas, año, tipo real de archivo). Fotos: JPG/PNG/WEBP, hasta 5 MB y máximo 5 por OT o reporte.
  Evidencia en `evidencias/revision_entradas_v2.2.txt`.
- **Evidencias de la versión actual (v2.2.1)**: `evidencias/pruebas_v2.2.1.txt` (208 pruebas OK), `cobertura.txt` (96 %),
  `recorrido_v2.2.txt` (recorrido con los 5 roles), `navegador_v2.2.1.txt` (filtros en navegador real), `check_deploy.txt`.
  Los archivos `*_v1.0` y `*_v1.1` se conservan como historial de versiones anteriores.
- **Por qué se decidió cada cosa**: busque `¿POR QUÉ ASÍ?` en el código (`grep -rn "POR QUÉ ASÍ" core emse`).

## 9. Qué incluir al entregar la carpeta

No incluir (el `.gitignore` ya los excluye): `.env`, `.clave_local`, `db.sqlite3`, `media/`, `__pycache__/`,
`.DS_Store`, `__MACOSX/` ni archivos `.zip`. Quien reciba el proyecto lo deja listo con:

```
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py cargar_demo
python manage.py test core
python manage.py runserver
```

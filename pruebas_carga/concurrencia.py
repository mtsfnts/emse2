"""Escrituras concurrentes: 10 usuarios crean a la vez la OT preventiva del mismo activo,
y 30 operadores envían reportes simultáneos. Se verifica en la base que no haya duplicados ni errores."""
# ¿POR QUÉ ASÍ? Las pruebas normales (manage.py test) ejecutan una petición a la vez y no detectan carreras entre
# usuarios. Este script dispara solicitudes REALMENTE simultáneas contra el servidor y luego cuenta en la base de datos.
# Así se demostró que en la v1.0 10 clics simultáneos creaban 10 OT, y que en la v1.1 queda 1.
import re, sys, json, threading, uuid, sqlite3, time  # threading: hilos; uuid: códigos únicos; sqlite3: contar en la base
import http.cookiejar, urllib.request, urllib.parse  # Peticiones HTTP con cookies
sys.path.insert(0, __import__("os").path.dirname(__file__))  # Permite importar carga.py de esta misma carpeta
from carga import sesion, BASE  # Reutiliza el inicio de sesión y la dirección del servidor (no se duplica código)

DB = sys.argv[1]  # Ruta de la base SQLite que se va a revisar (ej. db.sqlite3), recibida desde la terminal


# ¿POR QUÉ ASÍ? Cada sesión pide su propio token CSRF: Django lo liga a la cookie de esa sesión, así que no se
# puede reutilizar el token de otro usuario virtual.
def token(op, url):  # Abre un formulario y devuelve su token CSRF (sin él, Django rechaza el POST)
    html = op.open(BASE + url).read().decode()  # HTML del formulario
    return re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', html).group(1)  # Token CSRF


# ¿POR QUÉ ASÍ? Se devuelve el código HTTP aunque sea un error (409, 400...): lo que se quiere probar es que el sistema
# RESPONDA bien ante el choque, no que todas las solicitudes tengan éxito.
def post(op, url, datos):  # Envía un formulario y devuelve el código HTTP de la respuesta
    try:
        # Envía los datos con el Referer exigido por el CSRF de Django
        r = op.open(urllib.request.Request(BASE + url, urllib.parse.urlencode(datos).encode(), headers={"Referer": BASE + url}))
        return r.status  # Código de respuesta (200 = página mostrada tras la redirección)
    except urllib.error.HTTPError as e:
        return e.code  # Código de error (ej. 403, 404, 500)


db = sqlite3.connect(DB)  # Conexión directa a la base para CONTAR los resultados (no se confía en lo que diga la página)
# Activo con aviso y sin OT preventiva abierta
aid = db.execute("""select a.id from core_activo a where a.lectura_actual >= a.ultima_mantencion_en + a.umbral_aviso
   and not exists (select 1 from core_ordentrabajo o where o.activo_id=a.id and o.tipo='preventiva' and o.estado!='cerrada')
   order by a.id limit 1""").fetchone()[0]
url = f"/activos/{aid}/crear-ot/"  # Página de confirmación de la OT preventiva de ese equipo
ops = [sesion("mantencion") for _ in range(10)]  # 10 sesiones de Mantenimiento
toks = [token(op, url) for op in ops]  # Cada sesión con su propio token CSRF
# ¿POR QUÉ ASÍ? threading.Barrier(10) hace que los 10 hilos esperen en la 'línea de partida' y salgan juntos: así las
# solicitudes llegan al servidor casi en el mismo instante (si no, saldrían escalonadas y no habría choque real).
barrera = threading.Barrier(10); estados = []  # Barrera de partida y lista de códigos HTTP recibidos


# ¿POR QUÉ ASÍ? Cada hilo espera en la barrera y recién ahí envía el POST: así los 10 'clics' llegan juntos, que es
# justamente el caso que el 'if' de la vista no puede resolver solo y que la restricción única de la base sí.
def crear(i):  # Lo que hace el usuario i: esperar la partida y apretar 'Crear OT preventiva'
    barrera.wait(); estados.append(post(ops[i], url, {"csrfmiddlewaretoken": toks[i], "costo_estimado": 250000}))


hs = [threading.Thread(target=crear, args=(i,)) for i in range(10)]  # 10 hilos, uno por usuario
[h.start() for h in hs]; [h.join() for h in hs]  # Los arranca todos y espera a que terminen
# Cuenta en la BASE cuántas OT preventivas abiertas quedaron: el resultado correcto es 1 (RQ-19).
n_ot = db.execute("select count(*) from core_ordentrabajo where activo_id=? and tipo='preventiva' and estado!='cerrada'", (aid,)).fetchone()[0]

# 30 reportes simultáneos (cada uno con su UUID) + 10 reenvíos del mismo UUID
ops2 = [sesion("operador") for _ in range(30)]  # 30 sesiones de operador
toks2 = [token(op, "/reporte-entrega/") for op in ops2]  # Token CSRF de cada una
antes = db.execute("select count(*) from core_lectura").fetchone()[0]  # Lecturas antes de la prueba
# ¿POR QUÉ ASÍ? 10 de los 30 envíos usan el MISMO uuid (simula doble clic o reintento sin señal): deben guardarse como
# UNA sola lectura. Los otros 20 usan uuid distintos. Resultado esperado: 21 lecturas nuevas.
repetido = str(uuid.uuid4()); barrera2 = threading.Barrier(30); est2 = []


# ¿POR QUÉ ASÍ? Mismo esquema de barrera: 30 envíos simultáneos para comprobar que el uuid_envio deja pasar UNO
# solo de los repetidos y que ningún envío termina en error 500.
def reportar(i):  # Lo que hace el operador i
    u = repetido if i < 10 else str(uuid.uuid4())  # Los 10 primeros repiten el mismo uuid; el resto, uno nuevo
    barrera2.wait()  # Espera a que los 30 estén listos para salir juntos
    # Envía el reporte de entrega (valor alto con justificación para que pase las validaciones)
    est2.append(post(ops2[i], "/reporte-entrega/", {"csrfmiddlewaretoken": toks2[i], "activo": aid, "valor": 90000 + i, "justificacion": "Prueba de concurrencia",
                 "condicion": "operativo", "uuid_envio": u}))


hs = [threading.Thread(target=reportar, args=(i,)) for i in range(30)]  # 30 hilos
t = time.perf_counter(); [h.start() for h in hs]; [h.join() for h in hs]; dur = time.perf_counter() - t  # Ejecuta y mide
despues = db.execute("select count(*) from core_lectura").fetchone()[0]  # Lecturas después de la prueba
# Resultado en JSON (se guarda como evidencia: evidencias/concurrencia.json).
print(json.dumps({
  "crear_ot_simultaneo": {"solicitudes": 10, "codigos_http": sorted(estados), "ot_preventivas_abiertas_resultantes": n_ot},
  "reportes_simultaneos": {"solicitudes": 30, "uuid_distintos": 21, "codigos_http": sorted(set(est2)),
                           "lecturas_nuevas": despues - antes, "duracion_s": round(dur, 2)},
}, indent=1))

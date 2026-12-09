"""Prueba de rendimiento SIGA EMSE: N usuarios concurrentes con sesión propia (PR-19, PR-20, escrituras)."""
# ¿POR QUÉ ASÍ? El script usa SOLO la biblioteca estándar de Python (urllib, threading) y no herramientas como
# Locust o JMeter: cualquiera del equipo o el profesor lo ejecuta sin instalar nada extra.
# Alternativa descartada: Locust/JMeter; más potentes, pero agregan instalación y configuración para medir 3 escenarios.
import re, sys, time, json  # re: buscar el token CSRF en el HTML; time: medir; json: imprimir el resultado
from concurrent.futures import ThreadPoolExecutor  # Ejecuta a varios 'usuarios' al mismo tiempo (hilos)
import http.cookiejar, urllib.request, urllib.parse  # Navegador mínimo: cookies de sesión, peticiones y formularios

import os  # Para leer la variable de entorno SIGA_URL
# Dirección del servidor a probar. Se puede cambiar con la variable SIGA_URL sin editar el código.
BASE = os.environ.get("SIGA_URL", "http://127.0.0.1:8765")
# 30 usuarios simultáneos que hacen 10 solicitudes cada uno (300 solicitudes por escenario).
USUARIOS, REPETICIONES = 30, 10


# ¿POR QUÉ ASÍ? Cada usuario virtual inicia sesión DE VERDAD (con su cookie y el token CSRF), igual que un navegador.
# Medir páginas sin sesión no serviría: el sistema redirige al login y se estaría midiendo solo esa redirección.
def sesion(usuario):
    cj = http.cookiejar.CookieJar()  # 'Tarro' de cookies: guarda la cookie de sesión de este usuario
    # Abridor de páginas que usa esas cookies. ProxyHandler({}) evita pasar por un proxy del sistema.
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj), urllib.request.ProxyHandler({}))
    html = op.open(BASE + "/login/").read().decode()  # Abre el login (Django entrega la cookie CSRF)
    # Saca del HTML el token CSRF: Django rechaza cualquier formulario POST que no lo traiga.
    tok = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', html).group(1)
    # Envía usuario + clave de la demo + token. El 'Referer' es obligatorio para el CSRF de Django.
    op.open(urllib.request.Request(BASE + "/login/", urllib.parse.urlencode(
        {"username": usuario, "password": "siga1234", "csrfmiddlewaretoken": tok}).encode(), headers={"Referer": BASE + "/login/"}))
    return op  # Devuelve el 'navegador' ya con sesión iniciada


# ¿POR QUÉ ASÍ? Se mide con time.perf_counter() (reloj de alta precisión para medir intervalos) y no con time.time(),
# que puede saltar si el reloj del sistema se ajusta durante la prueba.
def medir(op, url):
    t = time.perf_counter()  # Marca de inicio
    try:
        r = op.open(BASE + url); r.read(); ok = r.status == 200  # Pide la página y la lee completa; OK si responde 200
    except Exception:
        ok = False  # Cualquier error (500, caída, tiempo agotado) cuenta como solicitud fallida
    return (time.perf_counter() - t) * 1000, ok  # Duración en milisegundos y si salió bien


# ¿POR QUÉ ASÍ? Se informa p50 y p95 (percentiles) y no solo el promedio: el promedio esconde a los usuarios que
# esperaron mucho. El p95 dice 'el 95 % de las solicitudes tardó menos que esto', que es lo que exige RN-09.
def escenario(nombre, urls):
    ops = [sesion("mantencion") for _ in range(USUARIOS)]  # 30 sesiones distintas (cuenta de Mantenimiento de la demo)
    tiempos, errores = [], 0  # Tiempos de todas las solicitudes y cantidad de errores

    # ¿POR QUÉ ASÍ? Cada usuario recorre las URL desplazado (i + k) para que no pidan todos la misma página a la vez y
    # se parezca más al uso real.
    def trabajo(i):  # Lo que hace el usuario número i
        res = []  # Sus mediciones
        for k in range(REPETICIONES):  # 10 solicitudes seguidas...
            res.append(medir(ops[i], urls[(i + k) % len(urls)]))  # ...rotando entre las URL del escenario
        return res  # Devuelve sus 10 mediciones

    t0 = time.perf_counter()  # Inicio del escenario completo
    with ThreadPoolExecutor(USUARIOS) as ex:  # 30 hilos = 30 usuarios al mismo tiempo
        for lista in ex.map(trabajo, range(USUARIOS)):  # Junta los resultados de cada usuario
            for ms, ok in lista:
                tiempos.append(ms); errores += (not ok)  # Guarda el tiempo y suma 1 si falló
    dur = time.perf_counter() - t0  # Duración total del escenario (para calcular solicitudes por segundo)
    tiempos.sort()  # Ordena de menor a mayor para poder sacar percentiles
    # Percentil q: el valor en la posición q de la lista ordenada (min evita salirse del final).
    p = lambda q: tiempos[min(len(tiempos) - 1, int(q * len(tiempos)))]
    # Resumen del escenario: mediana (p50), p95, máximo y solicitudes por segundo (rps).
    return {"escenario": nombre, "solicitudes": len(tiempos), "errores": errores, "p50_ms": round(p(.50)),
            "p95_ms": round(p(.95)), "max_ms": round(tiempos[-1]), "rps": round(len(tiempos) / dur, 1)}


# Solo se ejecuta al correr 'python pruebas_carga/carga.py' (concurrencia.py importa este archivo sin ejecutarlo).
if __name__ == "__main__":
    resultados = [
        # PR-19: hojas de vida de equipos distintos (de 13 en 13 para no repetir siempre el mismo).
        escenario("PR-19 Hoja de vida (ficha)", [f"/activos/{i}/" for i in range(7, 400, 13)]),
        # PR-20: el panel principal, que es la página más pesada (indicadores y listas).
        escenario("PR-20 Panel principal", ["/"]),
        # Listados grandes (con la base cargada con miles de OT).
        escenario("Listado de 10.000 OT", ["/ordenes/?estado=abierta", "/activos/"]),
    ]
    # Imprime el resultado en JSON: se guarda tal cual como evidencia (evidencias/carga_v1.1.json).
    print(json.dumps(resultados, ensure_ascii=False, indent=1))

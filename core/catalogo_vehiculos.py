"""Catálogo de marcas y modelos de equipos, tipos de combustible y reglas de patente chilena (v2.3).

Se usa en el formulario de registro de equipos (forms.ActivoForm) y en la pantalla (activo_form.html + app.js).
"""
# ¿POR QUÉ ASÍ? El catálogo vive en un archivo de Python y no en una tabla de la base de datos: cambia muy poco, no
# necesita migración y el formulario, la pantalla y las pruebas leen exactamente la misma lista.
# Alternativa descartada: una tabla Marca/Modelo con su pantalla de mantención; es más flexible, pero agrega dos
# tablas, una migración y otra pantalla de configuración para un dato que casi no cambia. Si la empresa necesitara
# agregar marcas sin programar, ese sería el siguiente paso (igual que se hizo con Tipos de equipo).
import re  # Expresiones regulares para revisar el formato de la patente

# Marca -> lista de modelos. Incluye las marcas de la flota de EMSE (camionetas, camiones, buses, grúas y grúas
# horquilla) y las más comunes en Chile para esos tipos de equipo.
# ¿POR QUÉ ASÍ? Un diccionario {marca: [modelos]} porque es justo lo que se necesita para el desplegable que depende
# de otro: se elige la marca y se muestran SOLO sus modelos. Se ordena alfabéticamente al usarlo (ver MARCAS_ORDENADAS).
MARCAS = {
    "Broderson": ["IC-20 1J 4X4", "IC-80 3H"],
    "Caterpillar": ["416F", "950H", "DP25N"],
    "Changan": ["MS 201 D/C Pick Up 1.2", "Hunter", "CS35"],
    "Chevrolet": ["Colorado", "D-Max", "Silverado", "N400"],
    "Ford": ["Ranger", "F-150", "Transit", "Cargo 1723"],
    "Foton": ["Tunland", "Aumark", "Auman"],
    "Freightliner": ["M2 106", "Cascadia"],
    "Great Wall": ["Poer", "Wingle 7"],
    "Grove": ["RT 530E", "GMK 3060"],
    "Hino": ["Serie 300", "Serie 500", "Serie 700"],
    "Hyster": ["H50FT", "HE OXT-BT"],
    "Hyundai": ["Porter", "H-1", "Staria", "HD65", "HD78"],
    "International": ["4300", "7400", "HX 520"],
    "Isuzu": ["D-Max", "NPR", "NQR", "FRR", "FVR"],
    "Iveco": ["Daily", "Tector", "Stralis"],
    "JAC": ["T6", "T8", "X200", "Sunray"],
    "Kia": ["Frontier K2700", "Sorento", "Carnival"],
    "Komatsu": ["FG 25T", "FG 30T-17", "PC200"],
    "Liebherr": ["LTM 1060-2", "LTM 1100"],
    "Marcopolo": ["LO 916", "Volare W9", "Senior"],
    "Maxus": ["T60", "T90", "Deliver 9", "V80"],
    "Mercedes-Benz": ["Sprinter", "Accelo", "Atego 1726", "Axor", "Actros", "MB 1720"],
    "Mitsubishi": ["L200", "Montero Sport", "Fuso Canter"],
    "Nissan": ["Navara", "NP300", "Frontier", "Urvan", "X-Trail"],
    "Peugeot": ["Partner", "Expert", "Boxer", "Landtrek"],
    "Scania": ["P 380", "PG 340", "G 410", "R 450"],
    "Terex": ["Demag AC-30", "RT 780"],
    "Toyota": ["Hilux", "Land Cruiser", "Fortuner", "Hiace", "Dyna", "8FG25"],
    "Volkswagen": ["Amarok", "Saveiro", "Constellation", "Delivery"],
    "Volvo": ["FH 540", "FM 440", "FMX 500", "VM 330"],
    "XCMG": ["QY75KN", "XCT25"],
}

# Marcas en orden alfabético sin importar mayúsculas (así 'JAC' y 'XCMG' quedan donde corresponde).
MARCAS_ORDENADAS = sorted(MARCAS, key=str.lower)

# ¿POR QUÉ ASÍ? Solo los 3 combustibles que pidió el equipo, escritos siempre igual: con una lista cerrada no aparecen
# 'diesel', 'DIESEL' y 'Petróleo' como si fueran combustibles distintos en los informes.
COMBUSTIBLES = ["Bencina", "Diésel", "Eléctrico"]

# ¿POR QUÉ ASÍ? 1980 como año mínimo porque así lo definió el equipo: un equipo más antiguo no se usa en la operación
# y un año menor casi siempre es un error de tipeo.
ANIO_MINIMO = 1980

# --- Patentes chilenas -------------------------------------------------------------------------------------------
# En Chile la patente cambió de formato en 2007 (Registro Civil):
#   - Formato antiguo (hasta 2007): 2 letras + 4 números            -> ej. AB1234 (se escribe AB·12·34)
#   - Formato nuevo (desde 2007):   4 letras sin vocales + 2 números -> ej. BCDF12 (se escribe BC·DF·12)
# El formato nuevo no usa vocales ni las letras M, N, Ñ y Q (para no formar palabras ni confundir letras).
LETRAS_PATENTE_NUEVA = "BCDFGHJKLPRSTVWXYZ"
PATENTE_ANTIGUA = re.compile(r"^[A-Z]{2}\d{4}$")  # AB1234
PATENTE_NUEVA = re.compile(rf"^[{LETRAS_PATENTE_NUEVA}]{{4}}\d{{2}}$")  # BCDF12
# ¿POR QUÉ ASÍ? El cambio de formato fue durante 2007: los equipos de 2006 o antes tienen formato antiguo, los de
# 2008 o después formato nuevo, y los de 2007 pueden tener cualquiera de los dos. Así se acepta todo lo real y se
# rechaza, por ejemplo, una camioneta 2020 con patente AB1234 (imposible: ese formato ya no se entregaba).
ANIO_ULTIMA_ANTIGUA = 2007  # Último año en que se entregó el formato antiguo
ANIO_PRIMERA_NUEVA = 2007  # Primer año del formato nuevo


# ¿POR QUÉ ASÍ? Se guarda la patente compacta (sin puntos, guiones ni espacios): la misma patente escrita como
# 'BC-DF-12', 'BCDF·12' o 'bcdf 12' queda igual, y la regla 'no puede repetirse' la detecta como repetida.
def compactar_patente(texto):
    """'bc·df-12 ' -> 'BCDF12'."""
    return re.sub(r"[\s.\-·]", "", (texto or "")).upper()  # Quita separadores y pasa a mayúsculas


# ¿POR QUÉ ASÍ? Devuelve el TEXTO de ayuda del formato esperado (y no solo sí/no): el mismo texto se muestra en el
# error del servidor y en la ayuda de la pantalla, así el usuario sabe exactamente qué escribir.
def formato_esperado(anio):
    """Explica qué formato de patente corresponde a un equipo de ese año."""
    if anio is None:
        return "Elija primero el año del equipo para saber el formato de la patente."
    if anio < ANIO_PRIMERA_NUEVA:  # 2006 o antes
        return f"Para un equipo {anio}: 2 letras y 4 números (ej. AB1234)."
    if anio > ANIO_ULTIMA_ANTIGUA:  # 2008 o después
        return f"Para un equipo {anio}: 4 letras sin vocales y 2 números (ej. BCDF12)."
    return f"Para un equipo {anio}: AB1234 (formato antiguo) o BCDF12 (formato nuevo)."


# ¿POR QUÉ ASÍ? Una función pura (recibe texto y año, devuelve sí/no) para probarla sola en las pruebas y usarla
# igual desde el formulario. La pantalla (app.js) aplica la misma regla solo como ayuda; la que vale es esta.
def patente_valida(patente, anio):
    """True si la patente (ya compactada) tiene el formato que corresponde al año del equipo."""
    antigua = bool(PATENTE_ANTIGUA.match(patente))  # ¿Formato AB1234?
    nueva = bool(PATENTE_NUEVA.match(patente))  # ¿Formato BCDF12?
    if anio < ANIO_PRIMERA_NUEVA:  # Equipo de 2006 o antes: solo formato antiguo
        return antigua
    if anio > ANIO_ULTIMA_ANTIGUA:  # Equipo de 2008 o después: solo formato nuevo
        return nueva
    return antigua or nueva  # Equipo de 2007: cualquiera de los dos


# ¿POR QUÉ ASÍ? Sirve para saber, al EDITAR un equipo antiguo, si su código guardado es una patente o un código
# interno (no se guardó esa elección en la base de datos: se deduce del propio texto).
def parece_patente(codigo):
    """True si el código tiene forma de patente chilena (antigua o nueva)."""
    c = compactar_patente(codigo)  # Sin separadores
    return bool(PATENTE_ANTIGUA.match(c) or PATENTE_NUEVA.match(c))

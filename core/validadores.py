"""validadores.py = reglas para revisar TEXTOS y NÚMEROS que escribe el usuario.

Se usan desde forms.py para que todos los formularios apliquen el mismo criterio
(revisión de entradas del 2 de diciembre, versión 2.2):
- Un nombre de persona solo lleva letras, espacios, apóstrofo y guion (ej. "María José", "O'Higgins", "Pérez-Soto").
- Un texto descriptivo (marca, faena, proveedor, contrato...) debe tener al menos una letra y no puede llevar < >.
- Una patente o código solo lleva letras, números y guion.
- Los números del negocio tienen un máximo razonable (evita costos de $99 mil millones o lecturas de 99.999.999 km).
"""
import re  # re = expresiones regulares: patrones para revisar textos

from django.core.exceptions import ValidationError  # ValidationError: el error que Django muestra junto al campo
from django.utils import timezone  # timezone: fecha de hoy con la hora de Chile (para el año máximo)

# Límites razonables para EMSE (se cambian aquí, en un solo lugar)
COSTO_MAXIMO = 999_999_999          # $999.999.999 por ítem u OT
LECTURA_MAXIMA = 9_999_999          # km u horas que puede marcar un equipo
SALTO_MAXIMO = {"km": 5_000, "h": 500}  # aumento en un solo reporte que exige justificación
ANIO_MINIMO = 1980                  # año de fabricación más antiguo aceptado (v2.3: antes 1950)

# Letras del español (con tildes, ü y ñ)
_LETRA = "A-Za-zÁÉÍÓÚÜÑáéíóúüñ"
# Nombre: palabras de letras separadas por un espacio, apóstrofo o guion (María José, O'Higgins)
_NOMBRE_PERSONA = re.compile(rf"^[{_LETRA}]+(?:[ '\-][{_LETRA}]+)*$")
_TIENE_LETRA = re.compile(rf"[{_LETRA}]")  # ¿Tiene al menos una letra en alguna parte?
# Código: letras/números en mayúscula separados por guion (CM-01, AB-CD-12)
_CODIGO = re.compile(r"^[A-Z0-9]+(?:-[A-Z0-9]+)*$")
# Usuario: empieza con letra, 3 a 30 caracteres, solo minúsculas, números, punto, guion o guion bajo
_USUARIO = re.compile(r"^[a-z][a-z0-9._-]{2,29}$")


# ¿POR QUÉ ASÍ? split() + join() quita espacios al inicio, al final y los repetidos del medio en una sola línea. Así
# 'Juan ' y 'Juan' no se guardan como dos valores distintos.
def limpiar(texto):
    """Quita espacios al inicio y al final y junta los espacios repetidos: '  Juan   Pérez ' -> 'Juan Pérez'."""
    return " ".join((texto or "").split())  # split() + join: quita espacios al inicio, al final y los dobles del medio


# ¿POR QUÉ ASÍ? Expresión regular con letras con tilde, ñ, apóstrofo y guion: acepta nombres reales chilenos
# (O'Higgins, Pérez-Cotapos) y rechaza números o símbolos. Está en validadores.py para que la usen todos los
# formularios.
def nombre_persona(texto, campo="El nombre"):
    """Nombre o apellido de una persona: solo letras, espacios, apóstrofo y guion. Mínimo 2 letras."""
    texto = limpiar(texto)  # Primero se limpian los espacios
    if len(texto) < 2 or not _NOMBRE_PERSONA.match(texto):  # Muy corto o con caracteres no permitidos...
        # ...se rechaza con un mensaje que dice qué se permite
        raise ValidationError(f"{campo} solo puede tener letras (con tildes), espacios, apóstrofo o guion.")
    return texto  # Devuelve el nombre ya limpio (es el que se guarda)


# ¿POR QUÉ ASÍ? Exige al menos una letra y bloquea < > (signos de etiquetas HTML): evita textos basura ('@@@',
# '12345') y código incrustado. Si está vacío no se revisa, porque 'obligatorio' lo controla Django aparte (una regla
# por cosa).
def texto_con_letras(texto, campo="Este campo", minimo=2):
    """Texto descriptivo: debe tener al menos una letra y no puede llevar los signos < >."""
    texto = limpiar(texto)  # Limpia espacios
    if not texto:  # Si quedó vacío...
        return texto  # ...no se revisa más (si el campo es obligatorio, Django ya lo exige aparte)
    if "<" in texto or ">" in texto:  # < y > son los signos de las etiquetas HTML: se bloquean para evitar código incrustado
        raise ValidationError(f"{campo} no puede llevar los signos < >.")  # Mensaje de error
    # Debe tener el largo mínimo y al menos una letra ('@@@' o '12345' no son una marca)
    if len(texto) < minimo or not _TIENE_LETRA.search(texto):
        raise ValidationError(f"{campo} debe tener al menos una letra (no solo números o símbolos).")  # Mensaje de error
    return texto  # Texto limpio


# ¿POR QUÉ ASÍ? Patentes y códigos en mayúscula y sin espacios: 'cm 01' y 'CM01' quedan iguales. Solo letras, números
# y guion, que es lo que usan las patentes chilenas y los códigos internos.
def codigo(texto, campo="El código"):
    """Patente, código interno o número de contrato: letras, números y guion. Se guarda en mayúsculas."""
    texto = limpiar(texto).upper().replace(" ", "")  # Limpia, pasa a mayúscula y quita espacios: 'cm 01' -> 'CM01'
    if not _CODIGO.match(texto):  # Si no cumple el patrón de código...
        # ...error con ejemplos
        raise ValidationError(f"{campo} solo puede tener letras, números y guion (ej.: CM-01, AB-CD-12).")
    return texto  # Código normalizado


# ¿POR QUÉ ASÍ? El usuario se guarda en minúscula y debe empezar con letra (3 a 30 caracteres): evita usuarios como
# '...' o '123' y que 'JPerez' y 'jperez' sean cuentas distintas.
def nombre_usuario(texto):
    """Nombre de usuario para iniciar sesión: empieza con letra; luego letras, números, punto, guion o guion bajo."""
    texto = limpiar(texto).lower()  # Limpia y pasa a minúscula: 'JPerez' -> 'jperez'
    if not _USUARIO.match(texto):  # Si no cumple el patrón de usuario...
        # ...error que explica las reglas
        raise ValidationError("Use de 3 a 30 caracteres: empiece con una letra y use solo letras sin tilde, "
                              "números, punto, guion o guion bajo (ej.: jperez).")
    return texto  # Usuario normalizado


# ¿POR QUÉ ASÍ? Un solo validador de montos con mínimo configurable: la OT exige mínimo $1 (regla del 15 %), los ítems
# aceptan $0. El tope COSTO_MAXIMO evita montos absurdos que arruinan los informes.
def costo(valor, campo="El costo", minimo=0):
    """Monto en pesos: entre `minimo` y COSTO_MAXIMO."""
    if valor is None:  # Campo opcional vacío...
        return valor  # ...se acepta tal cual
    if valor < minimo or valor > COSTO_MAXIMO:  # Fuera del rango permitido (negativo o absurdo)...
        # ...error; replace cambia la coma de miles por punto (formato chileno)
        raise ValidationError(f"{campo} debe estar entre ${minimo:,} y ${COSTO_MAXIMO:,}.".replace(",", "."))
    return valor  # Costo válido


# ¿POR QUÉ ASÍ? Tope de lectura (LECTURA_MAXIMA): ningún equipo real marca 10 millones de km. No hace falta revisar
# negativos porque el campo del modelo es PositiveIntegerField.
def lectura(valor, campo="La lectura"):
    """Kilometraje u horómetro: entre 0 y LECTURA_MAXIMA."""
    if valor is not None and valor > LECTURA_MAXIMA:  # Si supera la lectura máxima posible...
        # ...error con el máximo en formato chileno
        raise ValidationError(f"{campo} no puede superar {LECTURA_MAXIMA:,}.".replace(",", "."))
    return valor  # Lectura válida


# ¿POR QUÉ ASÍ? El año máximo se calcula cada vez (año actual + 1) y no se escribe fijo: un '2027' en el código
# quedaría obsoleto el próximo año. +1 porque existen 'modelos del año siguiente'.
def anio_fabricacion(valor):
    """Año del equipo: desde ANIO_MINIMO hasta el año siguiente al actual (modelos del próximo año)."""
    maximo = timezone.localdate().year + 1  # Año máximo: el próximo (un equipo puede ser 'modelo del año siguiente')
    if valor is not None and not (ANIO_MINIMO <= valor <= maximo):  # Si está fuera del rango 1980..año siguiente...
        raise ValidationError(f"El año debe estar entre {ANIO_MINIMO} y {maximo}.")  # ...error
    return valor  # Año válido


# ¿POR QUÉ ASÍ? Se mira la 'firma' del archivo (primeros bytes) y no la extensión: renombrar virus.exe a virus.pdf
# es trivial, pero sus primeros bytes siguen diciendo que no es un PDF.
def tipo_de_archivo(archivo):
    """Lee la 'firma' (primeros bytes) del archivo para saber qué es DE VERDAD, sin confiar en la extensión.
    Devuelve 'pdf', 'png', 'jpg', 'webp' o None."""
    inicio = archivo.read(12)  # Lee los primeros 12 bytes (la 'firma' del archivo)
    archivo.seek(0)  # Vuelve al inicio para que después se pueda guardar el archivo completo
    if inicio.startswith(b"%PDF"):  # Los PDF empiezan con '%PDF'
        return "pdf"  # Es un PDF
    if inicio.startswith(b"\x89PNG"):  # Los PNG empiezan con el byte 0x89 y 'PNG'
        return "png"  # Es un PNG
    if inicio.startswith(b"\xff\xd8"):  # Los JPG empiezan con los bytes FF D8
        return "jpg"  # Es un JPG
    if inicio[:4] == b"RIFF" and inicio[8:12] == b"WEBP":  # RIFF también lo usan WAV y AVI: se exige WEBP
        return "webp"  # Es un WEBP
    return None  # Ninguno de los permitidos

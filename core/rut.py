"""Validación de RUT chileno (dígito verificador módulo 11). RQ-01."""
import re  # Expresiones regulares (formato del RUT)

from django.core.exceptions import ValidationError  # Error que se muestra junto al campo

# Formato válido: 1 a 8 dígitos, guion opcional y dígito verificador (número o K).
_FORMATO = re.compile(r"^(\d{1,8})-?([\dkK])$")


# Deja el RUT sin puntos ni espacios y en mayúsculas.
# ¿POR QUÉ ASÍ? La limpieza va separada de la validación para poder reutilizarla (buscar, comparar, guardar) sin
# lanzar errores. Se pasa a mayúscula porque el dígito verificador puede ser 'k' o 'K'.
def limpiar_rut(valor):
    """Quita puntos y espacios: '12.345.678-5' -> '12345678-5'. No valida el dígito."""
    # Quita puntos y espacios y pasa a mayúscula (k -> K)
    return (valor or "").replace(".", "").replace(" ", "").strip().upper()


# Calcula el dígito verificador con el algoritmo módulo 11 (el oficial del RUT chileno).
# ¿POR QUÉ ASÍ? Se valida el dígito verificador (módulo 11) y no solo el formato: así se detecta un RUT mal tipeado
# (un número cambiado) antes de guardarlo, que es el error más común al digitar.
def digito_verificador(numero):
    suma, factor = 0, 2  # Suma acumulada y factor que empieza en 2
    # Recorre los dígitos de derecha a izquierda...
    for d in reversed(str(numero)):
        # ...multiplicando por 2, 3, 4, 5, 6, 7 y volviendo a 2.
        suma += int(d) * factor
        factor = 2 if factor == 7 else factor + 1  # Después de 7 vuelve a 2
    # 11 menos el resto de dividir la suma por 11.
    resto = 11 - (suma % 11)
    # Si da 11 es '0', si da 10 es 'K'; si no, ese número.
    return {11: "0", 10: "K"}.get(resto, str(resto))


# Valida el RUT y lo deja en formato estándar '12345678-5'.
# ¿POR QUÉ ASÍ? Se guarda en UN formato estándar (sin puntos, con guion): así unique=True de la base detecta
# duplicados aunque el usuario lo escriba con o sin puntos. Se quitan ceros a la izquierda para que '012345678-5' no
# sea distinto de '12345678-5'. Los mensajes de error dicen cómo escribirlo correctamente.
def normalizar_rut(valor):
    """Devuelve el RUT como '12345678-5' o lanza ValidationError con un mensaje de la operación."""
    limpio = limpiar_rut(valor)  # RUT sin puntos ni espacios
    m = _FORMATO.match(limpio)  # ¿Tiene la forma número-dígito?
    # Si no tiene el formato correcto: error.
    if not m:
        # Si no tiene guion o dígito: error con ejemplo
        raise ValidationError("Escriba el RUT con guion y dígito verificador, por ejemplo 12.345.678-5.")
    # Separa número y dígito verificador (quita ceros a la izquierda).
    numero, dv = m.group(1).lstrip("0") or "0", m.group(2).upper()
    # Si el dígito no corresponde al calculado: error.
    if digito_verificador(numero) != dv:
        # Si el dígito no corresponde al calculado: error
        raise ValidationError("El RUT no es válido: el dígito verificador no corresponde.")
    return f"{numero}-{dv}"  # RUT normalizado '12345678-5' (así se guarda)


# Versión para usar como validador de un campo en models.py.
# ¿POR QUÉ ASÍ? Envoltura para usarla como 'validators=[validar_rut]' en el modelo: Django espera una función que no
# devuelva nada y que lance ValidationError si está mal.
def validar_rut(valor):
    normalizar_rut(valor)  # Si es inválido, lanza el error; si no, no hace nada


# Para mostrar: le pone los puntos de miles.
# ¿POR QUÉ ASÍ? Formatear es SOLO para mostrar: en la base se guarda sin puntos. Si el valor viene mal formado se
# devuelve tal cual en vez de lanzar un error, para que una pantalla nunca se caiga por un dato antiguo.
def formatear_rut(valor):
    """'12345678-5' -> '12.345.678-5' (solo para mostrar)."""
    if not valor or "-" not in valor:  # Si está vacío o mal formado...
        return valor or ""  # ...se devuelve tal cual
    numero, dv = valor.split("-")  # Separa número y dígito
    return f"{int(numero):,}".replace(",", ".") + f"-{dv}"  # Agrega los puntos de miles: 12.345.678-5

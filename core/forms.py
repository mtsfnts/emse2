"""Capa de PRESENTACIÓN: formularios que validan formato y reglas simples antes de guardar.

Ingeniería de Software:
- La validación siempre ocurre en el servidor; los atributos del HTML (required, min, type=number) solo ayudan
  al usuario y se pueden saltar.
- Los errores se muestran junto al campo y se conserva lo escrito (usabilidad, prevención de errores).
- Datos de prueba válidos e inválidos de estas reglas: Actividad Práctica 19/11 y core/tests.py
  (PruebasUnitariasFormularios, PruebasRQ17ReporteEntrega).
"""
# forms.py = el REVISOR DE FORMULARIOS. Cada clase es un formulario: qué campos tiene y qué se revisa antes de guardar.
# Regla de Django: las funciones clean_<campo>() revisan UN campo; clean() revisa varios campos juntos.
# Si algo está mal, add_error() o ValidationError muestran el error JUNTO al campo y no se guarda nada.
# 
from django import forms
from django.contrib.auth import password_validation  # Reglas de contraseña definidas en settings.py
from django.contrib.auth.forms import AuthenticationForm  # Formulario de login de Django (se personaliza abajo)
from django.contrib.auth.models import Group, User  # Group = rol; User = cuenta
from django.core.exceptions import ValidationError  # Error que se muestra junto al campo
from django.db.models import Q  # Q: condiciones con 'o' (|)
from django.forms import inlineformset_factory  # Crea un grupo de formularios (uno por fila) ligados a la OT

# Tablas que usan estos formularios
from .models import (
    CHECKLIST_ENTREGA, ROLES, Activo, Contrato, DocumentoEquipo, ItemOT, Lectura, OrdenTrabajo, PerfilUsuario,
    TipoDocumento, TipoEquipo, activos_visibles, contratos_de, rol_de,
)
from .notificaciones import usuarios_con_rol  # v2.3: destinatarios de un aviso enviado a un rol
from .rut import normalizar_rut  # Valida y normaliza el RUT
# Reglas comunes para textos y números (core/validadores.py, versión 2.2).
from . import validadores as v
from . import catalogo_vehiculos as cat  # v2.3: marcas, modelos, combustibles y reglas de patente
from .validadores import COSTO_MAXIMO, LECTURA_MAXIMA, SALTO_MAXIMO  # Topes de costo, lectura y salto máximo
import datetime  # Fechas
import re  # Expresiones regulares
from django.utils import timezone  # Fecha de hoy en Chile

# Peso máximo de cada foto (5 MB) y de cada documento (10 MB).
MAX_MB_IMAGEN = 5    # tamaño máximo por fotografía (DEF-06)
MAX_MB_DOCUMENTO = 10  # Máximo por documento (PDF o foto)
# v2.2: máximo de fotos por OT y por reporte, formatos aceptados y lado máximo en píxeles.
MAX_FOTOS = 5        # ¿por qué 5? cubre "antes, durante, después" + 2 detalles; más fotos llenan el disco y nadie las revisa
FORMATOS_IMAGEN = {"jpg": "JPG", "png": "PNG", "webp": "WEBP"}  # los que generan los celulares y abre cualquier navegador
MAX_LADO_PX = 10000  # una foto de celular de 48 MP mide 8000 px; más que eso no es una foto normal


# Revisa una imagen: peso, formato real y medidas.
# ¿POR QUÉ ASÍ? Validar en el SERVIDOR y no solo en el navegador: el JavaScript se puede desactivar o saltar
# enviando la petición a mano. La pantalla ayuda al usuario; el servidor es el que decide.
def validar_imagen(archivo):
    """Rechaza archivos demasiado grandes, de formatos raros (GIF, BMP, TIFF...) o con medidas absurdas.
    ImageField ya verificó con Pillow que sea una imagen real; aquí se agregan las reglas del negocio."""
    # Si no se subió nada, no hay nada que revisar.
    if not archivo:
        return archivo  # Nada que revisar
    # 1024 * 1024 = bytes que tiene 1 MB.
    if archivo.size > MAX_MB_IMAGEN * 1024 * 1024:
        raise forms.ValidationError(f"Cada imagen debe pesar como máximo {MAX_MB_IMAGEN} MB.")  # Error de peso
    # Formato REAL según la firma del archivo (no la extensión): solo JPG, PNG o WEBP.
    # ¿Por qué no aceptar GIF o BMP? GIF puede ser animado (no es una foto) y BMP pesa mucho; ningún celular los genera.
    if v.tipo_de_archivo(archivo) not in FORMATOS_IMAGEN:
        raise forms.ValidationError("La foto debe ser JPG, PNG o WEBP.")  # Error de formato
    # Medidas: Pillow deja en archivo.image la imagen ya leída (ancho, alto).
    imagen = getattr(archivo, "image", None)
    if imagen is not None and max(imagen.size) > MAX_LADO_PX:  # Si el lado más largo supera el máximo...
        # ...error de medidas
        raise forms.ValidationError(f"La foto es demasiado grande (máximo {MAX_LADO_PX} píxeles por lado).")
    return archivo  # Foto válida


# Campo de fecha que muestra el calendario del navegador (type="date").
# ¿POR QUÉ ASÍ? Se usa el calendario nativo del navegador (input type="date") y no una librería de JavaScript:
# funciona en cualquier celular sin descargar nada y el usuario no puede escribir fechas con formato equivocado.
class FechaInput(forms.DateInput):
    input_type = "date"  # El navegador muestra un calendario

    # CONCEPTO · __init__ del formulario: se ejecuta al crearlo. Primero super().__init__() arma los campos; después se pueden
    #   cambiar (la lista de opciones, bloquearlos con disabled=True, hacerlos obligatorios).
    # ¿POR QUÉ ASÍ? El calendario del navegador SOLO entiende AAAA-MM-DD; si Django enviara 02/12/2026, el campo
    # aparecería vacío al editar. Por eso se fuerza ese formato aquí, una sola vez para todos los formularios.
    def __init__(self, **kwargs):  # Al crear el campo...
        super().__init__(format="%Y-%m-%d", **kwargs)  # ...usa el formato que entiende el calendario (AAAA-MM-DD)


# ---------------------------------------------------------------------------
# Acceso
# ---------------------------------------------------------------------------
# Formulario de LOGIN: el de Django, con mensajes de error en español.
# ¿POR QUÉ ASÍ? Se hereda el AuthenticationForm de Django (que ya compara el hash de la clave de forma segura) y solo
# se cambian los mensajes. El mensaje es genérico ('usuario o contraseña incorrectos') para no revelar qué usuarios
# existen (enumeración de cuentas).
class LoginForm(AuthenticationForm):
    # Mensajes de error del login en español y sin decir si el usuario existe
    error_messages = {
        # Mensaje genérico: no dice si falló el usuario o la contraseña (así no se revela qué usuarios existen).
        "invalid_login": "Usuario o contraseña incorrectos.",
        "inactive": "Esta cuenta está desactivada. Contacte al administrador.",
    }

    # Ajusta textos y ayudas de los campos (placeholder = texto gris de ejemplo).
    # ¿POR QUÉ ASÍ? autocomplete='username'/'current-password' permite que el gestor de contraseñas del celular
    # rellene los datos; autocapitalize='none' evita que el teléfono escriba 'Jperez' con mayúscula y falle el login.
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)  # Arma el formulario normal
        self.fields["username"].label = "Usuario"  # Etiqueta 'Usuario'
        # Atributos del campo usuario (autocompletar, etc.)
        self.fields["username"].widget.attrs.update({
            "placeholder": "Ej.: jperez", "autofocus": True, "autocomplete": "username",
            "autocapitalize": "none", "spellcheck": "false"})
        # Atributos del campo contraseña
        self.fields["password"].widget.attrs.update({
            "placeholder": "Su contraseña", "id": "id_password", "autocomplete": "current-password"})


# Formulario para CREAR o EDITAR UNA CUENTA (lo usa el administrador).
# ¿POR QUÉ ASÍ? Formulario normal (forms.Form) y no ModelForm porque guarda en DOS tablas a la vez (User de Django y
# PerfilUsuario con RUT y contratos) y además asigna el rol (Grupo). Un ModelForm solo maneja una tabla.
class CuentaForm(forms.Form):
    """RQ-01: administración crea y edita cuentas con nombre, RUT válido y no repetido, correo y rol."""

    # Campos del formulario: usuario, nombre, apellido, RUT, correo, rol, contratos y contraseña.
    username = forms.CharField(label="Usuario", max_length=150)
    first_name = forms.CharField(label="Nombre", max_length=150)  # Nombre (obligatorio)
    last_name = forms.CharField(label="Apellido", max_length=150)  # Apellido (obligatorio)
    # RUT con su ayuda
    rut = forms.CharField(label="RUT", max_length=14, help_text="Con guion y dígito verificador, por ejemplo 12.345.678-5.")
    email = forms.EmailField(label="Correo")  # Correo (Django revisa el formato)
    rol = forms.ChoiceField(label="Rol", choices=[(r, r) for r in ROLES])  # Rol: lista con los roles del sistema
    # Contratos donde trabaja (casillas para marcar). Solo aparecen contratos vigentes.
    contratos = forms.ModelMultipleChoiceField(
        label="Contratos donde trabaja", queryset=Contrato.objects.filter(activo=True), required=False,
        widget=forms.CheckboxSelectMultiple, help_text="Obligatorio para operadores: solo verán los equipos de estos contratos.",
    )
    # Contraseña y su repetición (se ocultan al escribir).
    password1 = forms.CharField(label="Contraseña inicial", widget=forms.PasswordInput, required=False)
    # Repetición de la contraseña
    password2 = forms.CharField(label="Repita la contraseña", widget=forms.PasswordInput, required=False)

    # Al armar el formulario: si se está editando, se llenan los campos con los datos actuales.
    # 'editor' = quien está usando el formulario (para impedir que el administrador se quite su propio rol).
    # ¿POR QUÉ ASÍ? Recibe 'usuario' (la cuenta que se edita) y 'editor' (quién está editando) como parámetros extra:
    # el formulario necesita saber ambas cosas para no compararse consigo mismo al revisar duplicados y para impedir
    # que el Administrador se quite su propio rol.
    def __init__(self, *args, usuario=None, editor=None, **kwargs):
        self.usuario = usuario  # Cuenta que se edita (None = nueva)
        self.editor = editor  # Quién edita
        if usuario is not None and not kwargs.get("data"):  # Si se edita y es la primera vez que se muestra...
            perfil = getattr(usuario, "perfil", None)  # Perfil (RUT y contratos)
            # ...los campos parten con los datos actuales
            kwargs["initial"] = {
                "username": usuario.username, "first_name": usuario.first_name, "last_name": usuario.last_name,
                "email": usuario.email, "rut": perfil.rut_formateado if perfil else "",
                "rol": usuario.groups.values_list("name", flat=True).first() or "Operador",
                "contratos": list(perfil.contratos.all()) if perfil else [],
            }
        super().__init__(*args, **kwargs)  # Arma el formulario
        # Usuario nuevo: la contraseña es obligatoria.
        if usuario is None:
            # Contraseña y repetición obligatorias
            self.fields["password1"].required = self.fields["password2"].required = True
        # Usuario existente: el nombre de usuario no se cambia y no se muestra la contraseña.
        else:
            self.fields["username"].disabled = True  # El usuario queda bloqueado
            del self.fields["password1"], self.fields["password2"]  # Se quitan los campos de contraseña

    # Revisa que el nombre de usuario no exista ya (sin importar mayúsculas).
    # CONCEPTO · clean_<campo>(): validación de UN campo. Django la llama sola dentro de is_valid(). Si el dato es malo
    #   se lanza ValidationError (aparece junto al campo); si es bueno, se DEVUELVE (lo devuelto es lo que se guarda).
    # ¿POR QUÉ ASÍ? Se compara con iexact (sin importar mayúsculas): 'JPerez' y 'jperez' serían la misma persona para
    # un humano y causarían confusión al entrar. El formato se revisa solo al crear para no romper cuentas antiguas.
    def clean_username(self):
        nombre = self.cleaned_data["username"].strip()  # Usuario sin espacios
        # v2.2: formato de usuario (empieza con letra; solo letras, números, punto, guion). Solo al crear.
        if self.usuario is None:
            nombre = v.nombre_usuario(nombre)  # Revisa el formato (solo si es nuevo)
        # ¿Ya existe (sin importar mayúsculas)?
        if self.usuario is None and User.objects.filter(username__iexact=nombre).exists():
            raise ValidationError("Ese nombre de usuario ya existe.")  # Error
        return nombre  # Usuario válido

    # v2.2: nombre y apellido solo con letras, espacios, apóstrofo o guion (rechaza "Juan123" o "@@@").
    # ¿POR QUÉ ASÍ? Nombre y apellido solo con letras, espacios, apóstrofo o guion (v2.2): aparecen en la auditoría y
    # en las OT, y un '@@@' o un 'Juan123' ensucia los registros. Se usa la función compartida de validadores.py para
    # que la regla sea igual en todos los formularios.
    def clean_first_name(self):
        return v.nombre_persona(self.cleaned_data["first_name"], "El nombre")  # Solo letras

    # ¿POR QUÉ ASÍ? Misma regla que el nombre (función compartida).
    def clean_last_name(self):  # Revisa el apellido
        return v.nombre_persona(self.cleaned_data["last_name"], "El apellido")  # Solo letras

    # Revisa el RUT: lo deja en formato estándar y comprueba que no esté en otra cuenta.
    # ¿POR QUÉ ASÍ? El RUT se normaliza (sin puntos, con guion) ANTES de buscar duplicados: así '12.345.678-5' y
    # '12345678-5' se detectan como el mismo. normalizar_rut también valida el dígito verificador (módulo 11).
    def clean_rut(self):
        # normalizar_rut (rut.py) también valida el dígito verificador.
        rut = normalizar_rut(self.cleaned_data["rut"])
        repetido = PerfilUsuario.objects.filter(rut=rut)  # ¿Otra cuenta tiene el mismo RUT?
        if self.usuario is not None:  # Si se edita...
            repetido = repetido.exclude(usuario=self.usuario)  # ...no se compara consigo misma
        if repetido.exists():  # Si existe...
            raise ValidationError("Ese RUT ya está registrado en otra cuenta.")  # ...error
        return rut  # RUT normalizado

    # Revisa que el correo no esté en otra cuenta.
    # ¿POR QUÉ ASÍ? El correo se guarda en minúscula y se compara sin mayúsculas: los correos no distinguen
    # mayúsculas, y dos cuentas con el mismo correo harían que la recuperación de contraseña llegue a la persona
    # equivocada.
    def clean_email(self):
        correo = self.cleaned_data["email"].strip().lower()  # Correo sin espacios y en minúscula
        repetido = User.objects.filter(email__iexact=correo)  # ¿Otra cuenta lo usa?
        if self.usuario is not None:  # Si se edita...
            repetido = repetido.exclude(pk=self.usuario.pk)  # ...no se compara consigo misma
        if repetido.exists():  # Si existe...
            raise ValidationError("Ese correo ya está registrado en otra cuenta.")  # ...error
        return correo  # Correo válido

    # Revisiones que involucran varios campos:
    # CONCEPTO · clean(): validación que mira VARIOS campos a la vez (ej. término >= inicio). Para marcar el error en un
    #   campo específico se usa self.add_error('campo', 'mensaje').
    # ¿POR QUÉ ASÍ? clean() general se usa para reglas que cruzan varios campos (rol + contratos, rol del propio
    # editor). Un operador sin contratos no vería ningún equipo; y el sistema nunca debe quedar sin un Administrador
    # activo.
    def clean(self):
        datos = super().clean()  # Revisiones de cada campo primero
        # un operador debe tener al menos un contrato (si no, no vería ningún equipo),
        if datos.get("rol") == "Operador" and not datos.get("contratos"):
            self.add_error("contratos", "Un operador debe trabajar en al menos un contrato.")  # Error junto a contratos
        # v2.2: nadie se quita su propio rol de Administrador (igual que no puede desactivarse a sí mismo),
        # y el sistema nunca queda sin un administrador activo.
        era_admin = self.usuario is not None and self.usuario.groups.filter(name="Administrador").exists()
        if era_admin and datos.get("rol") and datos["rol"] != "Administrador":  # Si le quitan el rol de Administrador...
            if self.editor is not None and self.editor.pk == self.usuario.pk:  # ...y es él mismo...
                # ...error
                self.add_error("rol", "No puede quitarse su propio rol de Administrador. Pídaselo a otro administrador.")
            # ...o es el último administrador activo...
            elif not User.objects.filter(groups__name="Administrador", is_active=True).exclude(pk=self.usuario.pk).exists():
                # ...error
                self.add_error("rol", "Es el único administrador activo: el sistema no puede quedar sin administrador.")
        if self.usuario is None:  # Solo al crear una cuenta
            p1, p2 = datos.get("password1"), datos.get("password2")  # Las dos contraseñas
            # las dos contraseñas deben coincidir,
            if p1 and p2 and p1 != p2:
                self.add_error("password2", "Las contraseñas no coinciden.")  # Error
            # y la contraseña debe cumplir las reglas de settings.py (mínimo 8, no común, no solo números, no parecida al nombre).
            elif p1:
                # Usuario temporal para comparar la clave con sus datos
                temporal = User(username=datos.get("username", ""), first_name=datos.get("first_name", ""),
                                last_name=datos.get("last_name", ""), email=datos.get("email", ""))
                try:  # Intenta validar
                    password_validation.validate_password(p1, temporal)  # Aplica las reglas de settings.py
                except ValidationError as e:
                    self.add_error("password1", e)  # Muestra todos los problemas de la clave
        return datos  # Datos revisados

    # Guarda la cuenta:
    # ¿POR QUÉ ASÍ? save() propio porque hay que guardar User, PerfilUsuario y Grupo juntos. set_password guarda la
    # contraseña con hash Argon2 (nunca en texto plano). Se reemplazan los grupos (no se agregan) para que cada
    # usuario tenga UN rol.
    def save(self):
        d = self.cleaned_data  # Datos ya validados
        # usa el usuario existente o crea uno nuevo,
        u = self.usuario or User(username=d["username"])
        u.first_name, u.last_name, u.email = d["first_name"], d["last_name"], d["email"]  # Nombre, apellido y correo
        if self.usuario is None:  # Solo si es nueva
            # set_password guarda la contraseña ENCRIPTADA (Argon2), nunca en texto plano,
            u.set_password(d["password1"])
        # is_staff solo para administradores,
        u.is_staff = d["rol"] == "Administrador"
        u.save()  # Guarda la cuenta
        # el rol se guarda como el grupo de Django (que trae sus permisos),
        u.groups.set([Group.objects.get_or_create(name=d["rol"])[0]])
        # y el perfil con el RUT y los contratos.
        perfil, _ = PerfilUsuario.objects.get_or_create(usuario=u)
        perfil.rut = d["rut"]  # RUT
        perfil.save()  # Guarda el perfil
        perfil.contratos.set(d["contratos"])  # Contratos del usuario
        return u  # Devuelve la cuenta


# Formulario de 'Mi cuenta': solo el correo.
# CONCEPTO · ModelForm: formulario armado a partir de un modelo (toma sus campos y tipos). Al llamar save()
#   crea o actualiza el registro. Form (sin Model) es un formulario libre, que no guarda solo.
# ¿POR QUÉ ASÍ? ModelForm con un solo campo (email): el usuario puede cambiar su correo, pero no su nombre, RUT ni
# rol. Al listar solo 'email' en fields, aunque alguien envíe otros datos a mano, Django los ignora.
class MiCorreoForm(forms.ModelForm):
    # ¿POR QUÉ ASÍ? fields = ['email'] es la lista blanca de lo que se puede modificar desde 'Mi cuenta'.
    class Meta:  # Configuración
        model = User  # Tabla de usuarios
        fields = ["email"]  # Solo el correo
        labels = {"email": "Correo"}  # Etiqueta

    # El correo no puede estar vacío ni repetido.
    # ¿POR QUÉ ASÍ? Se revisa vacío y repetido (excluyendo la propia cuenta). El modelo User de Django permite correo
    # vacío, pero aquí es necesario para recuperar la contraseña y recibir avisos.
    def clean_email(self):
        correo = self.cleaned_data["email"].strip().lower()  # Correo limpio
        if not correo:  # Si está vacío...
            raise ValidationError("Ingrese un correo.")  # ...error
        if User.objects.filter(email__iexact=correo).exclude(pk=self.instance.pk).exists():  # Si lo usa otra cuenta...
            raise ValidationError("Ese correo ya está registrado en otra cuenta.")  # ...error
        return correo  # Correo válido


# ---------------------------------------------------------------------------
# Reporte de entrega
# ---------------------------------------------------------------------------
# Campo para subir VARIAS fotos de una vez.
# ¿POR QUÉ ASÍ? Django no permite varios archivos en un campo por defecto; se activa allow_multiple_selected para que
# el operador elija varias fotos de una vez desde la galería en vez de subirlas una por una.
class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True  # Permite elegir varias fotos a la vez


# Campo de imágenes múltiples: cada foto se revisa por separado.
# ¿POR QUÉ ASÍ? Campo propio para revisar CADA foto por separado con las mismas reglas de una foto suelta
# (validar_imagen). 'accept' limita a JPG/PNG/WEBP para que el iPhone convierta sus HEIC a JPG al subirlas.
class MultipleImageField(forms.ImageField):
    # ¿POR QUÉ ASÍ? El widget con 'multiple' y 'data-max-fotos' se define aquí una vez; app.js lee data-max-fotos para
    # avisar en pantalla antes de enviar, y el servidor vuelve a revisarlo igual.
    def __init__(self, *args, **kwargs):  # Al crear el campo...
        # accept hace que el celular ofrezca la cámara o la galería. Se piden JPG/PNG/WEBP: así el iPhone convierte
        # sus fotos HEIC a JPG al subirlas (HEIC no lo muestran todos los navegadores).
        kwargs.setdefault("widget", MultipleFileInput(attrs={"accept": "image/jpeg,image/png,image/webp", "multiple": True,
                                                             "data-max-fotos": MAX_FOTOS}))
        super().__init__(*args, **kwargs)  # Arma el campo

    # Revisa cada archivo: ImageField comprueba con Pillow que sea una imagen REAL (no un PDF renombrado) y validar_imagen, el peso,
    # el formato y las medidas. v2.2: además, no más de MAX_FOTOS en un mismo envío.
    # ¿POR QUÉ ASÍ? Se revisa la CANTIDAD antes que cada foto: no se procesan 50 imágenes para después rechazarlas
    # (ahorra memoria del servidor). Cada foto pasa por Pillow (que sea imagen real) y por validar_imagen (peso,
    # formato, medidas).
    def clean(self, data, initial=None):
        single = super().clean  # Validación normal de Django para UN archivo
        # Normaliza: siempre trabaja con una lista (vacía si no subió nada).
        archivos = list(data) if isinstance(data, (list, tuple)) else ([data] if data else [])
        # Se revisa la CANTIDAD antes que cada foto: así no se procesan 50 imágenes para después rechazarlas.
        if len(archivos) > MAX_FOTOS:
            raise forms.ValidationError(f"Puede subir como máximo {MAX_FOTOS} fotos.")  # Error de cantidad
        return [validar_imagen(single(d, initial)) for d in archivos]  # Valida cada foto y devuelve la lista


# Formulario para subir fotos de evidencia de una OT.
# ¿POR QUÉ ASÍ? Formulario aparte para evidencias (y no dentro del de la OT): así las fotos se pueden subir en
# cualquier momento del trabajo sin reenviar todos los datos de la OT.
class EvidenciasForm(forms.Form):
    evidencias = MultipleImageField(required=False, label="Evidencia")  # Campo de varias fotos

    # v2.2: recibe cuántas fotos YA tiene la OT, para que el total nunca pase de MAX_FOTOS.
    # ¿POR QUÉ ASÍ? Se pasa cuántas fotos ya tiene la OT para controlar el TOTAL. Si solo se revisara cada envío, se
    # podrían subir 5 fotos muchas veces y llenar el disco.
    def __init__(self, *args, ya_subidas=0, **kwargs):
        super().__init__(*args, **kwargs)  # Arma el formulario
        self.ya_subidas = ya_subidas  # Recuerda cuántas tenía

    # Total = las que ya tiene + las nuevas. ¿Por qué contar las anteriores? Si no, se podría subir de a 5 muchas veces.
    # ¿POR QUÉ ASÍ? El mensaje dice cuántas fotos se pueden agregar todavía: un error que explica qué hacer ahorra
    # llamadas a soporte.
    def clean_evidencias(self):
        nuevas = self.cleaned_data.get("evidencias") or []  # Fotos nuevas
        if self.ya_subidas + len(nuevas) > MAX_FOTOS:  # Si en total pasan del máximo...
            disponibles = max(MAX_FOTOS - self.ya_subidas, 0)  # Cuántas quedan disponibles
            # Error que dice cuántas puede agregar
            raise forms.ValidationError(
                f"Cada OT admite como máximo {MAX_FOTOS} fotos de evidencia. Ya tiene {self.ya_subidas}; "
                f"puede agregar {disponibles} más.")
        return nuevas  # Fotos válidas


# Formulario del REPORTE DE ENTREGA del operador.
# ¿POR QUÉ ASÍ? ModelForm y no un Form suelto: toma los campos y tipos de models.py (no se repiten) y
# al guardar crea la Lectura directo. Las reglas de negocio extra van en clean().
class ReporteEntregaForm(forms.ModelForm):
    """RQ-17: lectura, condición, lista de revisión y fotos."""

    # Fotos (opcionales).
    fotos = MultipleImageField(required=False, label="Fotografías")
    # Identificador único del envío, oculto. Evita guardar dos veces el mismo reporte.
    uuid_envio = forms.UUIDField(widget=forms.HiddenInput, required=False)

    # ¿POR QUÉ ASÍ? ModelForm sobre Lectura con lista blanca de campos: el autor, la fecha y el equipo vigente los
    # pone el sistema, nunca el formulario. inputmode='numeric' abre el teclado numérico en el celular.
    class Meta:  # Configuración
        # Se basa en la tabla Lectura y usa estos campos.
        model = Lectura
        # Campos que se guardan en Lectura
        fields = ["activo", "valor", "condicion", "observaciones", "justificacion", "reporta_falla"]
        # Cómo se ve cada campo: inputmode=numeric abre el teclado numérico en el celular.
        # CONCEPTO · widgets: cómo se DIBUJA cada campo en HTML (calendario, casillas, radio, teclado numérico en el celular).
        widgets = {
            "valor": forms.NumberInput(attrs={"inputmode": "numeric", "min": 0}),
            "condicion": forms.RadioSelect,
            "observaciones": forms.Textarea(attrs={"rows": 3, "placeholder": "Describa ruidos, fugas, daños…"}),
            "justificacion": forms.TextInput(attrs={"placeholder": "Solo si la lectura es menor a la vigente"}),
        }
        # Etiquetas en español
        labels = {"activo": "Equipo", "justificacion": "Justificación",
                  "reporta_falla": "Reportar falla (crea una OT correctiva)"}
        # Mensajes de error en español, claros para el operador.
        error_messages = {
            "activo": {"required": "Seleccione el equipo que entrega.",
                       "invalid_choice": "Ese equipo no está asignado a sus contratos."},
            "valor": {"required": "Ingrese la lectura del kilometraje u horómetro.",
                      "invalid": "Ingrese solo números, sin puntos.",
                      "min_value": "La lectura no puede ser negativa."},
        }

    # Al armar el formulario:
    # ¿POR QUÉ ASÍ? La lista de equipos se arma con activos_visibles(usuario): el operador solo puede reportar equipos
    # de su contrato. Aunque envíe a mano el número de otro equipo, Django lo rechaza porque no está en el queryset.
    # Las preguntas del checklist se crean en un ciclo desde CHECKLIST_ENTREGA para agregar ítems sin tocar el HTML.
    def __init__(self, *args, usuario=None, **kwargs):
        super().__init__(*args, **kwargs)  # Arma el formulario
        # en la lista de equipos SOLO aparecen los que el usuario puede ver (los de su contrato),
        base = activos_visibles(usuario) if usuario is not None else Activo.objects.all()
        # menos los dados de baja,
        self.fields["activo"].queryset = base.exclude(estado="baja")
        self.fields["activo"].empty_label = "Seleccione un equipo"  # Primera opción de la lista
        # v2.3: cada equipo se muestra con su ESTADO (ej. «CM-01 · Camioneta — Disponible / En mantención»).
        # ¿POR QUÉ ASÍ? El operador ve al elegir si el equipo figura en mantención antes de entregarlo. Solo se MUESTRA:
        # no se bloquea ni se advierte, porque el reporte de entrega es justamente lo que informa el estado real
        # (bloquearlo impediría reportar). label_from_instance cambia solo el texto de la opción, no el valor enviado.
        # Alternativa descartada: un cuadro aparte que se actualiza con JavaScript al elegir; el texto en la misma
        # opción funciona sin JavaScript y en cualquier celular.
        self.fields["activo"].label_from_instance = lambda a: f"{a} — {a.get_estado_display()}"
        # y se agrega una pregunta OK / Observado / No aplica por cada ítem de la revisión de entrega.
        for clave, nombre in CHECKLIST_ENTREGA:
            # Pregunta del ítem
            self.fields[f"chk_{clave}"] = forms.ChoiceField(
                label=nombre, choices=[("ok", "OK"), ("observado", "Observado"), ("na", "No aplica")],
                initial="ok", widget=forms.RadioSelect, required=False,
            )

    # Lista de los campos de la revisión, para dibujarlos juntos en el HTML.
    # ¿POR QUÉ ASÍ? Devuelve los campos del checklist en orden para que la plantilla los dibuje con un solo ciclo.
    def campos_checklist(self):
        return [self[f"chk_{clave}"] for clave, _ in CHECKLIST_ENTREGA]  # Campos de la revisión en orden

    # Al guardar: junta las respuestas de la revisión en un JSON y guarda el identificador del envío.
    # ¿POR QUÉ ASÍ? Las respuestas del checklist se guardan juntas en un campo JSON (y no una columna por pregunta):
    # si se agrega una pregunta nueva no hace falta una migración. Se guarda el uuid_envio para detectar reenvíos
    # (doble clic).
    def save(self, commit=True):
        lectura = super().save(commit=False)  # Lectura sin guardar todavía
        # Respuestas como JSON {'frenos': 'ok', ...}
        lectura.checklist = {clave: self.cleaned_data.get(f"chk_{clave}") or "ok" for clave, _ in CHECKLIST_ENTREGA}
        lectura.uuid_envio = self.cleaned_data.get("uuid_envio")  # Código único del envío
        if commit:  # Si se pidió guardar...
            lectura.save()  # ...guarda
        return lectura  # Devuelve la lectura

    # v2.2: la lectura tiene un máximo (un equipo no marca 99.999.999 km).
    # ¿POR QUÉ ASÍ? Tope máximo de lectura (v2.2): 99.999.999 km no es un dato real y, una vez guardado, el equipo
    # quedaría 'con aviso' para siempre (la lectura nunca puede bajar).
    def clean_valor(self):
        return v.lectura(self.cleaned_data.get("valor"), "La lectura")  # Tope máximo

    # v2.2: observaciones y justificación sin espacios sobrantes y con largo máximo.
    # ¿POR QUÉ ASÍ? Largo máximo de 1.000 caracteres: protege la base y las pantallas de textos gigantes pegados por
    # error, y es suficiente para describir una observación.
    def clean_observaciones(self):
        texto = (self.cleaned_data.get("observaciones") or "").strip()  # Texto sin espacios sobrantes
        if len(texto) > 1000:  # Si es muy largo...
            raise ValidationError("Escriba como máximo 1.000 caracteres.")  # ...error
        return texto  # Texto válido

    # ¿POR QUÉ ASÍ? Se limpian espacios para que una justificación de solo espacios cuente como vacía y la regla de
    # 'lectura menor exige justificación' no se pueda engañar.
    def clean_justificacion(self):  # Justificación sin espacios sobrantes
        return v.limpiar(self.cleaned_data.get("justificacion"))  # Limpia espacios

    # REVISIONES DEL REPORTE (las que ve el operador si se equivoca):
    # ¿POR QUÉ ASÍ? Las reglas del reporte que cruzan campos van en clean(): lectura menor sin justificación, falla
    # sin descripción, salto de lectura sospechoso. El error se pone JUNTO al campo que hay que corregir (add_error)
    # para que el operador sepa exactamente qué arreglar.
    def clean(self):
        datos = super().clean()  # Revisiones de cada campo primero
        # Equipo y km/horas escritos.
        activo, valor = datos.get("activo"), datos.get("valor")
        # Si el número es MENOR al que ya tiene el equipo y no escribió una justificación...
        if activo and valor is not None and valor < activo.lectura_actual and not datos.get("justificacion"):
            # ...error junto al campo 'Justificación' explicando qué pasó.
            self.add_error(
                "justificacion",
                f"La lectura ingresada ({valor:,} {activo.unidad}) es menor que la vigente "
                f"({activo.lectura_actual:,} {activo.unidad}). Revise el valor o escriba aquí por qué.".replace(",", "."),
            )
        # v2.2: un AUMENTO muy grande en un solo reporte (más de 5.000 km o 500 h) también pide justificación,
        # porque probablemente es un error de tipeo y después no se puede bajar.
        elif (activo and valor is not None and valor - activo.lectura_actual > SALTO_MAXIMO.get(activo.unidad, 5000)
              and not datos.get("justificacion")):
            # Error junto a la justificación
            self.add_error(
                "justificacion",
                f"La lectura ingresada ({valor:,} {activo.unidad}) supera en más de {SALTO_MAXIMO.get(activo.unidad, 5000):,} "
                f"{activo.unidad} a la vigente ({activo.lectura_actual:,}). Revise el valor o escriba aquí por qué.".replace(",", "."),
            )
        # Si marcó 'Con falla' y no describió la falla: error.
        if datos.get("condicion") == "falla" and not datos.get("observaciones"):
            self.add_error("observaciones", "Describa la falla detectada.")  # Error junto a observaciones
        return datos  # Datos revisados


# ---------------------------------------------------------------------------
# Órdenes de trabajo
# ---------------------------------------------------------------------------
# Formulario para EDITAR UNA OT.
# ¿POR QUÉ ASÍ? ModelForm sobre OrdenTrabajo con la lista de campos editables. Se usa el mismo formulario para
# Mantenimiento y Bodega, pero con solo_items=True a Bodega se le bloquean todos los datos de la OT (v2.2).
class OrdenTrabajoForm(forms.ModelForm):
    # ¿POR QUÉ ASÍ? Calendarios nativos (FechaInput) y teclado numérico para que en el taller se llene rápido desde el
    # celular.
    class Meta:  # Configuración
        model = OrdenTrabajo  # Tabla OT
        # Campos que se editan
        fields = ["tipo", "estado", "responsable", "costo_estimado", "fecha_inicio", "fecha_termino",
                  "diagnostico", "trabajos_realizados", "lectura_al_cierre"]
        # Calendarios para las fechas, cajas de texto y teclado numérico.
        widgets = {
            "fecha_inicio": FechaInput(),
            "fecha_termino": FechaInput(),
            "diagnostico": forms.Textarea(attrs={"rows": 2}),
            "trabajos_realizados": forms.Textarea(attrs={"rows": 2}),
            "costo_estimado": forms.NumberInput(attrs={"min": 0, "inputmode": "numeric"}),
            "lectura_al_cierre": forms.NumberInput(attrs={"min": 0, "inputmode": "numeric"}),
        }
        labels = {"costo_estimado": "Costo estimado ($)", "lectura_al_cierre": "Lectura al cierre"}  # Etiquetas

    # Al armar el formulario ('solo_items=True' para Bodega: ve la OT pero no puede cambiar sus datos):
    # ¿POR QUÉ ASÍ? Las restricciones por rol se aplican al ARMAR el formulario: el responsable solo puede ser alguien
    # de Mantenimiento activo; Bodega recibe los campos deshabilitados (disabled hace que Django IGNORE lo que envíe
    # aunque lo modifique a mano en el navegador).
    def __init__(self, *args, solo_items=False, **kwargs):
        super().__init__(*args, **kwargs)  # Arma el formulario
        # v2.2: el responsable solo puede ser alguien de Mantenimiento con cuenta activa.
        # (si una OT antigua ya tenía otro responsable, se mantiene en la lista para no perder el dato).
        mantencion = Q(is_active=True, groups__name="Mantenimiento")
        if self.instance.pk and self.instance.responsable_id:  # Si la OT ya tenía responsable...
            mantencion |= Q(pk=self.instance.responsable_id)  # ...se suma a la lista
        # Lista de responsables posibles, sin repetir y ordenada
        self.fields["responsable"].queryset = User.objects.filter(mantencion).distinct().order_by("first_name")
        # v2.2: Bodega solo registra repuestos y costos; los datos de la OT quedan bloqueados para su rol.
        if solo_items:
            for campo in self.fields.values():  # Cada campo...
                campo.disabled = True  # ...queda bloqueado
        # en 'estado' no aparece 'cerrada': para cerrar hay que usar el botón de cierre, que revisa las reglas.
        # ¿POR QUÉ ASÍ? 'Cerrada' no aparece en la lista: si se pudiera elegir, alguien cerraría la OT sin pasar por
        # las validaciones del cierre (trabajos, lectura, costos, regla del 15 %).
        self.fields["estado"].choices = [c for c in OrdenTrabajo.ESTADOS if c[0] != "cerrada"]
        # El costo estimado se fija al abrir la OT; después no se cambia (base de la regla del 15 %)
        # si la OT ya tenía costo estimado, el campo queda bloqueado (no se puede cambiar después).
        # ¿POR QUÉ ASÍ? El costo estimado se congela una vez puesto: si se pudiera subir después, cualquiera evitaría la
        # regla del 15 % subiendo el estimado justo antes de cerrar.
        if self.instance.pk and self.instance.costo_estimado is not None:
            self.fields["costo_estimado"].disabled = True  # Bloqueado

    # v2.2: el costo estimado va de $1 a $999.999.999. Con $0 no se podría comparar y se saltaría la regla del 15 %.
    # ¿POR QUÉ ASÍ? Mínimo $1 (v2.2): con $0 la comparación del 15 % siempre 'pasaba' y la OT se cerraba sin pedir
    # aprobación (defecto crítico encontrado en la revisión de entradas).
    def clean_costo_estimado(self):
        # Mínimo $1 (con $0 la regla del 15 % no tendría sentido)
        return v.costo(self.cleaned_data.get("costo_estimado"), "El costo estimado", minimo=1)

    # v2.2: lectura al cierre con máximo.
    # ¿POR QUÉ ASÍ? Mismo tope de lectura que el reporte (función compartida lectura()).
    def clean_lectura_al_cierre(self):
        return v.lectura(self.cleaned_data.get("lectura_al_cierre"), "La lectura al cierre")  # Tope máximo

    # v2.2: textos largos con un máximo razonable.
    # ¿POR QUÉ ASÍ? Textos largos con máximo 2.000 caracteres, revisados por una sola función (_texto_largo) para no
    # repetir la regla.
    def clean_diagnostico(self):
        return self._texto_largo("diagnostico")  # Máximo 2.000 caracteres

    # ¿POR QUÉ ASÍ? Misma regla que el diagnóstico.
    def clean_trabajos_realizados(self):  # Trabajos realizados
        return self._texto_largo("trabajos_realizados")  # Máximo 2.000 caracteres

    # ¿POR QUÉ ASÍ? Método auxiliar privado (con _ al inicio): concentra la regla de textos largos en un lugar.
    def _texto_largo(self, campo, maximo=2000):  # Revisión común de textos largos
        texto = (self.cleaned_data.get(campo) or "").strip()  # Texto limpio
        if len(texto) > maximo:  # Si es muy largo...
            raise ValidationError(f"Escriba como máximo {maximo:,} caracteres.".replace(",", "."))  # ...error
        return texto  # Texto válido

    # Revisión de fechas:
    # ¿POR QUÉ ASÍ? Reglas de fechas en clean(): término no antes del inicio, término no en el futuro (se registra
    # cuando terminó) e inicio dentro de un rango razonable. Fechas del año 1900 o 2999 aparecieron en la revisión
    # v2.2. La lectura al cierre tampoco puede saltar demasiado sobre la del equipo (probable error de tipeo).
    def clean(self):
        datos = super().clean()  # Revisiones de cada campo primero
        inicio, termino = datos.get("fecha_inicio"), datos.get("fecha_termino")  # Fechas
        hoy = timezone.localdate()  # Hoy
        # la fecha de término no puede ser anterior a la de inicio,
        if inicio and termino and termino < inicio:
            # Término antes que inicio: error
            self.add_error("fecha_termino", "La fecha de término no puede ser anterior a la fecha de inicio.")
        # v2.2: el trabajo no puede terminar en el futuro,
        elif termino and termino > hoy:
            # Término en el futuro: error
            self.add_error("fecha_termino", "La fecha de término no puede ser futura: se registra cuando el trabajo terminó.")
        # v2.2: el inicio no puede ser más de 1 año antes de que existiera la OT ni más de 1 año en el futuro.
        if inicio:
            # Fecha en que se creó la OT
            creada = timezone.localdate(self.instance.creada) if self.instance.pk and self.instance.creada else hoy
            # Inicio fuera del rango razonable...
            if inicio < creada - datetime.timedelta(days=365) or inicio > hoy + datetime.timedelta(days=365):
                # ...error
                self.add_error("fecha_inicio", "Revise la fecha de inicio: debe estar dentro del año anterior a la OT y no más de un año en el futuro.")
        # v2.2: la lectura al cierre no puede saltar muy por encima de la del equipo (probable error de tipeo).
        cierre = datos.get("lectura_al_cierre")
        activo = self.instance.activo if self.instance.pk else None  # Equipo de la OT
        # Si la lectura al cierre sube demasiado de golpe...
        if activo is not None and cierre is not None and cierre - activo.lectura_actual > SALTO_MAXIMO.get(activo.unidad, 5000):
            # ...error (probable error de tipeo)
            self.add_error("lectura_al_cierre", f"La lectura al cierre supera en más de {SALTO_MAXIMO.get(activo.unidad, 5000):,} "
                           f"{activo.unidad} a la del equipo ({activo.lectura_actual:,}). Revise el valor.".replace(",", "."))
        return datos  # Datos revisados


# Formulario de la confirmación de OT preventiva: solo pide el costo estimado (mínimo 0).
# ¿POR QUÉ ASÍ? Formulario mínimo: la confirmación de la OT preventiva solo pide el costo estimado, porque el resto
# (equipo, tipo, contrato) lo pone el sistema. min_value=1 por la misma razón que en la OT (regla del 15 %).
class CrearOTPreventivaForm(forms.Form):
    # v2.2: mínimo $1 (con $0 se saltaría la regla del 15 %) y máximo $999.999.999.
    costo_estimado = forms.IntegerField(label="Costo estimado de la mantención ($)", min_value=1, max_value=COSTO_MAXIMO,
                                        widget=forms.NumberInput(attrs={"inputmode": "numeric"}))


# Formset de ítems: varios formularios (uno por repuesto/servicio) dentro de la OT, con una fila vacía extra y opción de borrar.
# v2.2: cada ítem (repuesto/servicio) se revisa con estas reglas.
# ¿POR QUÉ ASÍ? Un formulario por repuesto (formset) y no una tabla de texto: cada fila se valida por separado y el
# error aparece en la fila exacta que está mal.
class ItemOTForm(forms.ModelForm):
    # Cantidad: un número mayor que 0, con unidad opcional (ej. "2", "1,5", "20 L", "3 kg"). Rechaza "abc", "-3" o "0".
    _CANTIDAD = re.compile(r"^(\d+(?:[.,]\d+)?)\s*([A-Za-zÁÉÍÓÚáéíóúñÑ]{0,10}\.?)$")

    # ¿POR QUÉ ASÍ? Lista blanca de columnas por ítem. Los atributos min/max en pantalla ayudan al usuario, pero la
    # revisión real está en los clean_* del servidor.
    class Meta:  # Configuración
        model = ItemOT  # Tabla de repuestos/servicios
        # Campos de cada fila
        fields = ["categoria", "descripcion", "proveedor", "cantidad", "costo_previsto", "costo_real", "estado"]
        # Teclado numérico y topes en pantalla
        widgets = {"costo_previsto": forms.NumberInput(attrs={"min": 0, "max": COSTO_MAXIMO, "inputmode": "numeric"}),
                   "costo_real": forms.NumberInput(attrs={"min": 0, "max": COSTO_MAXIMO, "inputmode": "numeric"})}

    # ¿POR QUÉ ASÍ? La descripción debe tener letras (rechaza '@@@' o '12345'): un ítem sin nombre no sirve para saber
    # qué se compró.
    def clean_descripcion(self):  # Revisa el ítem
        return v.texto_con_letras(self.cleaned_data.get("descripcion"), "El ítem")  # Debe tener letras

    # ¿POR QUÉ ASÍ? Misma regla que la descripción, para el proveedor.
    def clean_proveedor(self):  # Revisa el proveedor
        return v.texto_con_letras(self.cleaned_data.get("proveedor"), "El proveedor")  # Debe tener letras

    # ¿POR QUÉ ASÍ? La cantidad es texto (no número) porque en taller se usan unidades: '2 L', '4 un', '1,5 kg'. Se
    # valida con una expresión regular: número mayor que 0 + unidad opcional. Así se rechaza 'abc' o '-3' sin obligar
    # a una tabla de unidades.
    def clean_cantidad(self):  # Revisa la cantidad
        texto = v.limpiar(self.cleaned_data.get("cantidad"))  # Sin espacios sobrantes
        m = self._CANTIDAD.match(texto)  # ¿Número + unidad opcional?
        if not m or float(m.group(1).replace(",", ".")) <= 0:  # Si no calza o es 0 o negativo...
            # ...error con ejemplos
            raise ValidationError('Escriba una cantidad mayor que 0, con unidad si corresponde (ej.: 2, 1,5 o 20 L).')
        return texto  # Cantidad válida

    # ¿POR QUÉ ASÍ? Costo entre $0 y el máximo (COSTO_MAXIMO): un costo de $99 mil millones distorsiona todos los
    # informes.
    def clean_costo_previsto(self):  # Revisa el costo previsto
        return v.costo(self.cleaned_data.get("costo_previsto"), "El costo previsto")  # Entre $0 y el máximo

    # ¿POR QUÉ ASÍ? Misma regla que el costo previsto.
    def clean_costo_real(self):  # Revisa el costo real
        return v.costo(self.cleaned_data.get("costo_real"), "El costo real")  # Entre $0 y el máximo


# Un formulario de ítem por fila, ligados a la OT
# CONCEPTO · Formset: varios formularios iguales juntos (una fila por repuesto) ligados a un registro padre (la OT).
#   Django sabe cuáles son nuevos, cuáles se modificaron y cuáles se marcaron para borrar.
ItemFormSet = inlineformset_factory(
    OrdenTrabajo, ItemOT, form=ItemOTForm,
    fields=["categoria", "descripcion", "proveedor", "cantidad", "costo_previsto", "costo_real", "estado"],
    extra=1, can_delete=True,
)


# Formulario de aprobación de costo: decisión y motivo obligatorio.
# ¿POR QUÉ ASÍ? Formulario simple con decisión (radio) y motivo obligatorio: queda registrado POR QUÉ se aprobó u
# observó un sobrecosto. Radio en vez de lista desplegable porque son solo 2 opciones y se ven de una vez.
class AprobacionForm(forms.Form):
    # Aprobar u observar el costo
    decision = forms.ChoiceField(label="Decisión", choices=[("aprobada", "Aprobar"), ("observada", "Observar")],
                                 widget=forms.RadioSelect)
    # Motivo (se exige al observar)
    motivo = forms.CharField(label="Motivo", widget=forms.Textarea(attrs={"rows": 3}),
                             error_messages={"required": "Escriba el motivo de la decisión."})


# ---------------------------------------------------------------------------
# Documentos y HSEQ
# ---------------------------------------------------------------------------
# Formulario para SUBIR UN DOCUMENTO de un equipo.
# ¿POR QUÉ ASÍ? ModelForm sobre DocumentoEquipo: el estado (pendiente), quién lo subió y la fecha los pone el sistema,
# no el formulario. El documento siempre parte 'pendiente' hasta que HSEQ lo revise.
class DocumentoForm(forms.ModelForm):
    """RQ-09: se sube desde el teléfono (foto o PDF) con fecha de emisión y de vencimiento."""

    # ¿POR QUÉ ASÍ? accept (JPG, PNG, WEBP o PDF) para que en el celular se ofrezca la cámara o el PDF. Es solo una
    # ayuda: la revisión real es la 'firma' del archivo en clean_archivo.
    class Meta:  # Configuración
        model = DocumentoEquipo  # Tabla de documentos
        fields = ["tipo", "archivo", "fecha_emision", "fecha_vencimiento"]  # Campos
        # Calendarios y tipos de archivo aceptados
        widgets = {
            # Acepta fotos o PDF.
            "archivo": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp,application/pdf"}),
            "fecha_emision": FechaInput(),
            "fecha_vencimiento": FechaInput(),
        }
        # Mensajes de error en español
        error_messages = {
            "archivo": {"required": "Adjunte la foto o el PDF del documento."},
            "fecha_emision": {"required": "Indique la fecha de emisión."},
            "fecha_vencimiento": {"required": "Indique la fecha de vencimiento."},
        }

    # Al armar el formulario:
    # ¿POR QUÉ ASÍ? Solo tipos de documento vigentes en la lista, y una ayuda con los documentos que exige ESTE tipo
    # de equipo, para que quien sube sepa qué le falta.
    def __init__(self, *args, activo=None, **kwargs):
        super().__init__(*args, **kwargs)  # Arma el formulario
        # solo tipos de documento vigentes,
        qs = TipoDocumento.objects.filter(activo=True)
        self.fields["tipo"].queryset = qs  # Lista de tipos
        self.fields["tipo"].empty_label = "Seleccione el tipo de documento"  # Primera opción
        # y una ayuda con los documentos que exige este tipo de equipo.
        if activo is not None:
            # Texto de ayuda
            self.fields["tipo"].help_text = "Exigidos para este tipo de equipo: " + (
                ", ".join(activo.tipo.documentos_exigidos.values_list("nombre", flat=True)) or "ninguno")

    # Revisión del archivo:
    # ¿POR QUÉ ASÍ? Se revisa la 'firma' del archivo (primeros bytes) y no la extensión: un virus renombrado a .pdf
    # tiene la extensión correcta pero no la firma. Solo PDF, PNG, JPG o WEBP (v2.2) y máximo 10 MB.
    def clean_archivo(self):
        archivo = self.cleaned_data["archivo"]  # Archivo subido
        # no más de 10 MB,
        if archivo.size > MAX_MB_DOCUMENTO * 1024 * 1024:
            raise ValidationError(f"El archivo debe pesar como máximo {MAX_MB_DOCUMENTO} MB.")  # Error de peso
        # lee la 'firma' del archivo (sus primeros bytes) para saber qué es DE VERDAD, sin confiar en la extensión.
        # v2.2: solo PDF, PNG, JPG o WEBP (antes se colaban GIF y archivos RIFF como audio WAV o video AVI).
        if v.tipo_de_archivo(archivo) not in ("pdf", "png", "jpg", "webp"):
            raise ValidationError("Suba un PDF o una foto (JPG, PNG o WEBP) del documento.")  # Error de formato
        return archivo  # Archivo válido

    # Revisión de fechas:
    # ¿POR QUÉ ASÍ? Fechas del documento: vencimiento no antes de la emisión, emisión no en el futuro ni de hace más
    # de 30 años, y no se sube un documento ya vencido (no serviría para habilitar el equipo).
    def clean(self):
        datos = super().clean()  # Revisiones de cada campo primero
        emision, vence = datos.get("fecha_emision"), datos.get("fecha_vencimiento")  # Fechas
        hoy = timezone.localdate()  # Hoy
        # el vencimiento no puede ser anterior a la emisión,
        if emision and vence and vence < emision:
            self.add_error("fecha_vencimiento", "El vencimiento no puede ser anterior a la emisión.")  # Error
        # v2.2: un documento no puede estar emitido en el futuro ni hace más de 30 años,
        if emision and (emision > hoy or emision < hoy - datetime.timedelta(days=365 * 30)):
            self.add_error("fecha_emision", "La fecha de emisión no puede ser futura ni de hace más de 30 años.")  # Error
        # v2.2: no se sube un documento ya vencido (no habilita al equipo) ni con una vigencia de más de 15 años.
        if vence and vence < hoy:
            self.add_error("fecha_vencimiento", "El documento ya está vencido: suba el documento vigente.")  # Error
        elif emision and vence and vence > emision + datetime.timedelta(days=365 * 15):  # Vigencia de más de 15 años...
            # ...error (probable error de tipeo)
            self.add_error("fecha_vencimiento", "Revise la fecha: la vigencia no puede superar 15 años.")
        return datos  # Datos revisados


# Formulario de revisión de HSEQ: aprobar, observar o rechazar, con motivo obligatorio.
# ¿POR QUÉ ASÍ? Tres decisiones (aprobar, observar, rechazar) con motivo obligatorio cuando no se aprueba:
# Administración ve el motivo para saber qué corregir.
class RevisionDocumentoForm(forms.Form):
    """RQ-10: HSEQ aprueba, observa o rechaza, siempre con un motivo que administración ve."""

    # Aprobar, observar o rechazar
    decision = forms.ChoiceField(label="Decisión", widget=forms.RadioSelect, choices=[
        ("aprobado", "Aprobar"), ("observado", "Observar"), ("rechazado", "Rechazar")])
    # Motivo (se exige si no se aprueba)
    motivo = forms.CharField(label="Motivo", widget=forms.Textarea(attrs={"rows": 3}),
                             error_messages={"required": "Escriba el motivo: administración lo verá."})


# ---------------------------------------------------------------------------
# Asignaciones y consulta de flota
# ---------------------------------------------------------------------------
# Formulario de ASIGNACIÓN: equipo, contrato y fechas. Las reglas de fondo están en servicios.crear_asignacion.
# ¿POR QUÉ ASÍ? El formulario solo revisa el formato (equipo, contrato, fechas). Las reglas de negocio (documentos, OT
# abiertas, solape) están en servicios.crear_asignacion para no duplicarlas entre pantalla, pruebas y comandos.
class AsignacionForm(forms.Form):
    # Solo equipos que no están de baja y contratos vigentes.
    activo = forms.ModelChoiceField(label="Equipo", queryset=Activo.objects.exclude(estado="baja"),
                                    empty_label="Seleccione un equipo")
    # Solo contratos vigentes
    contrato = forms.ModelChoiceField(label="Contrato", queryset=Contrato.objects.filter(activo=True),
                                      empty_label="Seleccione un contrato")
    desde = forms.DateField(label="Desde", widget=FechaInput())  # Fecha de inicio
    hasta = forms.DateField(label="Hasta", widget=FechaInput())  # Fecha de término


# Formulario para suspender una asignación: motivo obligatorio.
# ¿POR QUÉ ASÍ? Motivo obligatorio y corto (200): se informa a los operadores afectados y queda en la auditoría.
class SuspenderAsignacionForm(forms.Form):
    # Motivo obligatorio
    motivo = forms.CharField(label="Motivo de la suspensión", max_length=200,
                             error_messages={"required": "Indique el motivo: se informa a los operadores."})


# Filtros de la CONSULTA DE FLOTA (todos opcionales).
# ¿POR QUÉ ASÍ? Todos los filtros son opcionales (required=False) para que el usuario pueda buscar por lo que sepa.
# Solo aparecen tipos y contratos vigentes (v2.2).
class ConsultaFlotaForm(forms.Form):
    # Filtro por tipo (solo vigentes)
    tipo = forms.ModelChoiceField(label="Tipo", queryset=TipoEquipo.objects.filter(activo=True), required=False,
                                  empty_label="Todos")
    # v2.2: solo contratos vigentes (antes aparecían también los desactivados).
    contrato = forms.ModelChoiceField(label="Contrato", queryset=Contrato.objects.filter(activo=True), required=False,
                                      empty_label="Todos")
    estado = forms.ChoiceField(label="Estado", required=False, choices=[("", "Todos")] + Activo.ESTADOS)  # Filtro por estado
    desde = forms.DateField(label="Disponible desde", required=False, widget=FechaInput())  # Desde
    hasta = forms.DateField(label="Disponible hasta", required=False, widget=FechaInput())  # Hasta

    # Revisión de las fechas:
    # ¿POR QUÉ ASÍ? Si llena una sola fecha se piden ambas: 'disponible desde el lunes' sin fecha final no se puede
    # responder. Y la final no puede ser anterior a la inicial.
    def clean(self):
        datos = super().clean()  # Revisiones de cada campo primero
        desde, hasta = datos.get("desde"), datos.get("hasta")  # Fechas
        # si llenó una sola, se piden ambas,
        if bool(desde) != bool(hasta):
            self.add_error("hasta" if desde else "desde", "Indique ambas fechas para buscar disponibilidad.")  # Error
        # y la final no puede ser anterior a la inicial.
        elif desde and hasta < desde:
            self.add_error("hasta", "La fecha final no puede ser anterior a la inicial.")  # Error
        return datos  # Datos revisados


# ---------------------------------------------------------------------------
# Configuración del negocio desde la propia aplicación (RQ-05, RQ-06, RQ-08)
# El personal ya no necesita entrar al administrador técnico de Django.
# ---------------------------------------------------------------------------
# Formulario para REGISTRAR O EDITAR UN EQUIPO.
# ¿POR QUÉ ASÍ? ModelForm sobre Activo con lista blanca: el contrato y el estado NO se editan aquí porque los calcula
# el sistema (asignaciones, OT, documentos). Si se pudieran editar a mano, se podría 'desbloquear' un equipo sin
# documentos.
class ActivoForm(forms.ModelForm):
    """RQ-05: datos mínimos obligatorios y patente/código único sin importar mayúsculas.
    El contrato y el estado no se editan aquí: los calculan las asignaciones, las OT y los documentos."""

    # v2.3: ¿el equipo tiene patente chilena o un código interno? (las grúas horquilla y la maquinaria no tienen patente)
    # ¿POR QUÉ ASÍ? Es un campo SOLO del formulario (no una columna nueva): sirve para decidir qué regla se aplica al
    # código. Al editar se deduce del propio código guardado (cat.parece_patente), así no hace falta migrar datos.
    # Alternativa descartada: exigir patente a todos los equipos; las grúas horquilla de la flota no tienen patente.
    # No es obligatorio porque la pantalla siempre lo envía marcado; si falta (ej. desde el admin técnico, que no lo
    # muestra), se deduce del código escrito, igual que al editar.
    identificacion = forms.ChoiceField(
        label="Identificación", widget=forms.RadioSelect, required=False,
        choices=[("patente", "Patente chilena"), ("codigo", "Código interno (equipo sin patente)")],
    )

    # ¿POR QUÉ ASÍ? La lista fields es la lista blanca de lo que el Administrador puede tocar.
    class Meta:  # Configuración
        model = Activo  # Tabla de equipos
        # Campos que se pueden llenar. El contrato y el estado NO: los calcula el sistema.
        fields = [
            "codigo", "nombre", "tipo", "marca", "modelo", "anio", "numero_serie", "combustible", "faena", "foto",
            "unidad", "intervalo", "umbral_aviso", "ultima_mantencion_en", "lectura_actual",
            "manual", "version_manual",
        ]
        # Foto: solo imágenes; manual: solo PDF.
        widgets = {"foto": forms.FileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}), "unidad": forms.RadioSelect,
                   "manual": forms.FileInput(attrs={"accept": "application/pdf"})}
        # Textos de ayuda bajo cada campo
        help_texts = {
            "codigo": "Se guarda en mayúsculas, sin puntos ni guiones si es patente. No puede repetirse.",
            "intervalo": "Cada cuánto se hace la mantención preventiva (ej. 10.000 km o 250 h).",
            "umbral_aviso": "Lectura en la que se avisa a Mantenimiento; debe ser menor o igual al intervalo.",
            "ultima_mantencion_en": "Lectura del equipo en su última mantención preventiva.",
            "lectura_actual": "Kilometraje u horómetro actual.",
        }

    # Al armar el formulario:
    # ¿POR QUÉ ASÍ? Marca, modelo, año y foto se hacen obligatorios aquí (y no en el modelo) para no romper equipos
    # antiguos cargados sin esos datos; se exigen a partir de ahora. En 'tipo' aparecen los vigentes más el que ya
    # tenía.
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)  # Arma el formulario
        # marca, modelo, año y foto son obligatorios,
        for campo in ["marca", "modelo", "anio", "foto"]:
            if campo in self.fields:  # Si el campo existe...
                self.fields[campo].required = True  # ...es obligatorio
        # y en 'tipo' solo aparecen tipos vigentes (más el que ya tenía el equipo, si se está editando).
        if "tipo" in self.fields:
            vigentes = Q(activo=True)  # Tipos vigentes...
            if self.instance.pk and self.instance.tipo_id:  # Si se edita...
                vigentes |= Q(pk=self.instance.tipo_id)  # ...más el tipo que ya tenía
            self.fields["tipo"].queryset = TipoEquipo.objects.filter(vigentes)  # Lista de tipos
            self.fields["tipo"].empty_label = "Seleccione…"  # Primera opción
        # v2.3: marca, modelo, año y combustible pasan a ser listas desplegables.
        self._preparar_desplegables()

    # v2.3: arma las listas desplegables de marca, modelo, año y combustible.
    # ¿POR QUÉ ASÍ? Se reemplazan los campos de texto por ChoiceField en el formulario (no en el modelo): la columna en la
    # base sigue siendo texto, así los equipos ya cargados (ej. 'CHANGAN', 'GASOLINA 93') no se pierden ni exigen
    # migración. Si se EDITA un equipo cuyo valor no está en el catálogo, ese valor se agrega a la lista para no
    # obligar a cambiarlo; los equipos NUEVOS solo pueden elegir del catálogo.
    # Alternativa descartada: choices=... en el modelo; obligaría a migrar y a corregir a mano los datos antiguos.
    def _preparar_desplegables(self):
        actual = self.instance if self.instance.pk else None  # Equipo que se edita (o None si es nuevo)

        # Marca: solo las del catálogo (+ la que ya tenía el equipo que se edita).
        marcas = list(cat.MARCAS_ORDENADAS)  # Marcas en orden alfabético
        if actual and actual.marca and actual.marca not in marcas:  # Marca antigua fuera del catálogo...
            marcas.append(actual.marca)  # ...se conserva para poder editar el equipo
        self.fields["marca"] = forms.ChoiceField(
            label="Marca", choices=[("", "Seleccione…")] + [(m, m) for m in marcas])

        # Modelo: agrupado por marca (<optgroup>). Sin JavaScript se ven todos agrupados; con JavaScript app.js deja
        # solo los modelos de la marca elegida.
        grupos = [(m, [(mod, mod) for mod in cat.MARCAS[m]]) for m in cat.MARCAS_ORDENADAS]
        if actual and actual.modelo and actual.modelo not in cat.MARCAS.get(actual.marca, []):  # Modelo antiguo...
            grupos.append((actual.marca or "Otro", [(actual.modelo, actual.modelo)]))  # ...se conserva
        self.fields["modelo"] = forms.ChoiceField(
            label="Modelo", choices=[("", "Seleccione primero la marca…")] + grupos)

        # Año: del próximo año hacia atrás hasta 1980 (lo más común arriba: equipos recientes).
        # ¿POR QUÉ ASÍ? TypedChoiceField con coerce=int: se elige de una lista y Django entrega un número, igual que
        # antes, así la regla de anio_fabricacion y la columna de la base no cambian.
        maximo = timezone.localdate().year + 1  # Año siguiente (modelos del próximo año)
        anios = list(range(maximo, v.ANIO_MINIMO - 1, -1))  # Ej. 2027, 2026, ..., 1980
        if actual and actual.anio and actual.anio not in anios:  # Año antiguo fuera del rango...
            anios.append(actual.anio)  # ...se conserva para poder editar
        self.fields["anio"] = forms.TypedChoiceField(
            label="Año", coerce=int, choices=[("", "Seleccione…")] + [(str(a), str(a)) for a in anios])
        # (Se pasan como texto '2005': si fueran números, el formato chileno los mostraría como '2.005'.)

        # Combustible: Bencina, Diésel o Eléctrico (opcional: hay maquinaria donde no aplica).
        opciones = list(cat.COMBUSTIBLES)
        if actual and actual.combustible and actual.combustible not in opciones:  # Valor antiguo (ej. 'GAS')...
            opciones.append(actual.combustible)  # ...se conserva
        self.fields["combustible"] = forms.ChoiceField(
            label="Combustible", required=False, choices=[("", "Seleccione…")] + [(c, c) for c in opciones])

        # Identificación: al editar se deduce del código guardado; en un equipo nuevo parte en 'Patente chilena'.
        self.fields["identificacion"].initial = (
            "patente" if (actual is None or cat.parece_patente(actual.codigo)) else "codigo")

    # Revisa que la patente no exista ya (sin importar mayúsculas) y la guarda en mayúsculas.
    # ¿POR QUÉ ASÍ? Patente con letras, números y guion; comparación sin mayúsculas para detectar duplicados antes de
    # que la base lance un error técnico. Así el usuario ve un mensaje claro junto al campo.
    def clean_codigo(self):
        # v2.2: solo letras, números y guion (rechaza "@@@" o emojis).
        codigo = v.codigo(self.cleaned_data["codigo"], "La patente o código")
        # ¿Otro equipo con el mismo código?
        repetido = Activo.objects.filter(codigo__iexact=codigo).exclude(pk=self.instance.pk)
        if repetido.exists():  # Si existe...
            raise forms.ValidationError("Ya existe un equipo con esa patente o código interno.")  # ...error
        return codigo  # Código válido

    # Revisa el peso de la foto.
    # ¿POR QUÉ ASÍ? Se reutiliza validar_imagen (peso, formato y medidas), la misma regla de las fotos de reportes.
    def clean_foto(self):
        return validar_imagen(self.cleaned_data.get("foto"))  # Peso, formato y medidas

    # v2.2: el manual debe ser un PDF de verdad (antes se aceptaba cualquier archivo llamado .pdf).
    # ¿POR QUÉ ASÍ? El manual se revisa por su firma real de PDF y con un máximo de 20 MB (v2.2): antes se aceptaba
    # cualquier archivo llamado .pdf.
    def clean_manual(self):
        manual = self.cleaned_data.get("manual")  # Manual subido
        if manual and hasattr(manual, "read") and getattr(manual, "size", 0):  # Si se subió un archivo nuevo...
            if manual.size > MAX_MB_DOCUMENTO * 2 * 1024 * 1024:  # Más de 20 MB...
                raise ValidationError(f"El manual debe pesar como máximo {MAX_MB_DOCUMENTO * 2} MB.")  # ...error
            if v.tipo_de_archivo(manual) != "pdf":  # Si no es un PDF real...
                raise ValidationError("El manual debe ser un archivo PDF.")  # ...error
        return manual  # Manual válido

    # v2.2: textos con al menos una letra y sin < > (rechaza "@@@" o solo números donde no corresponde).
    # ¿POR QUÉ ASÍ? Textos con al menos una letra y sin < > (función compartida texto_con_letras).
    def clean_nombre(self):
        return v.texto_con_letras(self.cleaned_data.get("nombre"), "El nombre del equipo")  # Debe tener letras

    # ¿POR QUÉ ASÍ? Misma regla de texto con letras.
    def clean_marca(self):  # Revisa la marca
        # v2.3: ChoiceField ya revisó que la marca esté en la lista (catálogo o la que tenía el equipo).
        return self.cleaned_data.get("marca")

    # ¿POR QUÉ ASÍ? Misma regla de texto con letras.
    def clean_combustible(self):  # Revisa el combustible
        # v2.3: ChoiceField ya revisó que sea Bencina, Diésel, Eléctrico (o el valor que tenía el equipo).
        return self.cleaned_data.get("combustible")

    # ¿POR QUÉ ASÍ? Misma regla de texto con letras.
    def clean_faena(self):  # Revisa la faena
        return v.texto_con_letras(self.cleaned_data.get("faena"), "La faena")  # Debe tener letras

    # Modelo, N° de serie y versión del manual pueden mezclar letras y números, pero no ser solo símbolos.
    # ¿POR QUÉ ASÍ? Modelo, N° de serie y versión pueden mezclar letras y números (ej. 'HD-785'), por eso usan otra
    # regla.
    def clean_modelo(self):
        # v2.3: el modelo viene de la lista; que corresponda a la marca elegida se revisa en clean().
        return self.cleaned_data.get("modelo")

    # ¿POR QUÉ ASÍ? Misma regla alfanumérica que el modelo.
    def clean_numero_serie(self):  # Revisa el N° de serie
        return self._alfanumerico("numero_serie", "El N° de serie")  # Letras o números

    # ¿POR QUÉ ASÍ? Misma regla alfanumérica que el modelo.
    def clean_version_manual(self):  # Revisa la versión del manual
        return self._alfanumerico("version_manual", "La versión del manual")  # Letras o números

    # ¿POR QUÉ ASÍ? Función auxiliar común: letras o números, sin solo símbolos ni < > (evita inyectar HTML en textos
    # que se muestran en pantalla).
    def _alfanumerico(self, campo, nombre):  # Revisión común: letras o números, sin < >
        texto = v.limpiar(self.cleaned_data.get(campo))  # Texto limpio
        if texto and (not any(ch.isalnum() for ch in texto) or "<" in texto or ">" in texto):  # Solo símbolos o con < >...
            raise ValidationError(f"{nombre} debe tener letras o números (no solo símbolos).")  # ...error
        return texto  # Texto válido

    # v2.2: año de fabricación razonable (v2.3: de 1980 al próximo año).
    # ¿POR QUÉ ASÍ? Año entre 1980 y el próximo año: un equipo más antiguo no se usa en la operación y un año fuera
    # de ese rango es un error. Aunque ahora el año se elige de una lista, se vuelve a revisar en el servidor porque
    # alguien puede enviar el formulario modificado a mano.
    def clean_anio(self):
        return v.anio_fabricacion(self.cleaned_data.get("anio"))  # Entre 1980 y el próximo año

    # v2.2: intervalo y aviso de al menos 1, y ninguna lectura sobre el máximo.
    # ¿POR QUÉ ASÍ? Intervalo mayor que 0 (v2.2): con 0 el equipo estaría siempre 'con mantención pendiente'.
    def clean_intervalo(self):
        valor = v.lectura(self.cleaned_data.get("intervalo"), "El intervalo")  # Tope máximo
        if valor is not None and valor < 1:  # Si es 0...
            raise ValidationError("El intervalo de mantención debe ser mayor que 0.")  # ...error
        return valor  # Intervalo válido

    # ¿POR QUÉ ASÍ? Aviso mayor que 0, por la misma razón que el intervalo.
    def clean_umbral_aviso(self):  # Revisa el aviso
        valor = v.lectura(self.cleaned_data.get("umbral_aviso"), "El aviso")  # Tope máximo
        if valor is not None and valor < 1:  # Si es 0...
            raise ValidationError("El aviso debe ser mayor que 0.")  # ...error
        return valor  # Aviso válido

    # ¿POR QUÉ ASÍ? Tope máximo de lectura (función compartida).
    def clean_ultima_mantencion_en(self):  # Revisa la última mantención
        return v.lectura(self.cleaned_data.get("ultima_mantencion_en"), "La lectura de la última mantención")  # Tope máximo

    # ¿POR QUÉ ASÍ? Al editar, la lectura actual NO puede bajar (v2.2): si bajara, se saltaría la regla del reporte de
    # entrega y se podría 'esconder' kilometraje para evitar una mantención.
    def clean_lectura_actual(self):  # Revisa la lectura actual
        valor = v.lectura(self.cleaned_data.get("lectura_actual"), "La lectura actual")  # Tope máximo
        # v2.2: al editar, la lectura actual NO puede bajar. Si bajara, se saltaría la regla del reporte de entrega
        # (que nunca permite reducir la lectura vigente). self.instance todavía tiene el valor guardado.
        if self.instance.pk and valor is not None and valor < self.instance.lectura_actual:
            # Error
            raise ValidationError(
                f"La lectura actual no puede bajar (hoy es {self.instance.lectura_actual:,} {self.instance.unidad}).".replace(",", "."))
        return valor  # Lectura válida

    # Revisiones que cruzan campos:
    # ¿POR QUÉ ASÍ? Reglas que cruzan campos: aviso no mayor que el intervalo (también existe como restricción en la
    # base) y última mantención no mayor que la lectura actual. Se revisan en el formulario para mostrar un mensaje
    # claro antes de que la base rechace el dato.
    def clean(self):
        datos = super().clean()  # Revisiones de cada campo primero
        intervalo, aviso = datos.get("intervalo"), datos.get("umbral_aviso")  # Intervalo y aviso
        # el aviso no puede ser mayor que el intervalo (ej. aviso 11.000 con intervalo 10.000),
        if intervalo and aviso is not None and aviso > intervalo:
            self.add_error("umbral_aviso", "El aviso debe llegar antes del intervalo de mantención.")  # Error
        # v2.2: la última mantención no puede estar por encima de la lectura actual del equipo.
        ultima, actual = datos.get("ultima_mantencion_en"), datos.get("lectura_actual")
        # Si la última mantención es mayor que la lectura actual...
        if ultima is not None and actual is not None and ultima > actual:
            # ...error
            self.add_error("ultima_mantencion_en", "La lectura de la última mantención no puede ser mayor que la lectura actual.")

        # v2.3: el modelo debe ser de la marca elegida.
        # ¿POR QUÉ ASÍ? La pantalla ya muestra solo los modelos de la marca, pero el servidor lo revisa igual: alguien
        # podría enviar 'Toyota' + 'Actros' modificando el formulario. Un modelo antiguo del equipo que se edita se acepta.
        marca, modelo = datos.get("marca"), datos.get("modelo")
        es_el_mismo = self.instance.pk and (marca, modelo) == (self.instance.marca, self.instance.modelo)
        if marca and modelo and not es_el_mismo and modelo not in cat.MARCAS.get(marca, []):
            self.add_error("modelo", f"El modelo «{modelo}» no corresponde a la marca {marca}. Elija uno de la lista.")

        # v2.3: si es patente chilena, su formato debe corresponder al año del equipo.
        # ¿POR QUÉ ASÍ? Se revisa en clean() (y no en clean_codigo) porque necesita DOS campos: el código y el año.
        # Solo se revisa si el año es válido: si el año tiene error, ese error ya se muestra junto al año.
        codigo, anio = datos.get("codigo"), datos.get("anio")
        identificacion = datos.get("identificacion") or ("patente" if cat.parece_patente(codigo) else "codigo")
        if identificacion == "patente" and codigo and anio and "anio" not in self.errors:
            patente = cat.compactar_patente(codigo)  # 'BC-DF-12' -> 'BCDF12'
            if not cat.patente_valida(patente, anio):  # Formato que no corresponde al año
                self.add_error("codigo", f"La patente no tiene el formato chileno que corresponde. {cat.formato_esperado(anio)}")
            # La patente compacta no puede estar ya registrada (ej. 'BCDF12' y 'BC-DF-12' son la misma).
            elif Activo.objects.filter(codigo__iexact=patente).exclude(pk=self.instance.pk).exists():
                self.add_error("codigo", "Ya existe un equipo con esa patente o código interno.")
            else:
                datos["codigo"] = patente  # Se guarda compacta
        return datos  # Datos revisados


# Formulario de contrato: número único (en mayúsculas) y denominación.
# ¿POR QUÉ ASÍ? Formulario corto (número y denominación). El campo 'activo' no se edita aquí: se cambia con el botón
# Activar/Desactivar, que revisa las asignaciones vigentes.
class ContratoForm(forms.ModelForm):
    # ¿POR QUÉ ASÍ? Ayudas (help_texts) con ejemplos para que el número se escriba siempre igual (CT-01).
    class Meta:  # Configuración
        model = Contrato  # Tabla de contratos
        fields = ["numero", "denominacion"]  # Campos
        # Ayudas
        help_texts = {"numero": "Ej.: CT-01. No puede repetirse.", "denominacion": "Nombre que verá el personal, ej.: FAENA NORTE."}

    # ¿POR QUÉ ASÍ? Número de contrato único sin importar mayúsculas: 'ct-01' y 'CT-01' serían el mismo contrato.
    def clean_numero(self):  # Revisa el número
        # v2.2: letras, números y guion.
        numero = v.codigo(self.cleaned_data["numero"], "El número de contrato")
        # Si ya existe (sin importar mayúsculas)...
        if Contrato.objects.filter(numero__iexact=numero).exclude(pk=self.instance.pk).exists():
            raise ValidationError("Ya existe un contrato con ese número.")  # ...error
        return numero  # Número válido

    # ¿POR QUÉ ASÍ? La denominación es lo que ve el personal: debe tener letras.
    def clean_denominacion(self):  # Revisa la denominación
        # v2.2: con al menos una letra y sin < >.
        return v.texto_con_letras(self.cleaned_data["denominacion"], "La denominación")


# Base común: revisa que el nombre no se repita. La heredan los dos formularios de abajo.
# ¿POR QUÉ ASÍ? Clase base reutilizable (herencia): TipoDocumento y TipoEquipo tienen la misma regla de 'nombre único
# sin importar mayúsculas'. Se usa self._meta.model para que la misma revisión funcione con ambas tablas.
class _NombreUnicoForm(forms.ModelForm):
    # ¿POR QUÉ ASÍ? Se excluye el propio registro (exclude pk) para que editar sin cambiar el nombre no dé error de
    # duplicado.
    def clean_nombre(self):  # Revisa el nombre
        # v2.2: con al menos una letra y sin < >.
        nombre = v.texto_con_letras(self.cleaned_data["nombre"], "El nombre")
        if self._meta.model.objects.filter(nombre__iexact=nombre).exclude(pk=self.instance.pk).exists():  # Si ya existe...
            raise ValidationError("Ya existe un registro con ese nombre.")  # ...error
        return nombre  # Nombre válido


# Formulario de tipo de documento.
# ¿POR QUÉ ASÍ? Hereda la regla de nombre único de _NombreUnicoForm; solo declara su tabla y su campo.
class TipoDocumentoForm(_NombreUnicoForm):
    # ¿POR QUÉ ASÍ? Un único campo: el nombre del tipo de documento.
    class Meta:  # Configuración
        model = TipoDocumento  # Tabla
        fields = ["nombre"]  # Campos
        help_texts = {"nombre": "Ej.: Revisión técnica, SOAP, Certificación de grúa."}  # Ayuda


# Formulario de tipo de equipo, con los documentos que exige.
# ¿POR QUÉ ASÍ? Hereda la regla de nombre único y agrega los documentos exigidos como casillas
# (CheckboxSelectMultiple): se ven todas las opciones a la vez, más claro que una lista de selección múltiple con
# Ctrl+clic.
class TipoEquipoForm(_NombreUnicoForm):
    # ¿POR QUÉ ASÍ? Casillas de verificación para elegir varios documentos exigidos.
    class Meta:  # Configuración
        model = TipoEquipo  # Tabla
        fields = ["nombre", "documentos_exigidos"]  # Campos
        widgets = {"documentos_exigidos": forms.CheckboxSelectMultiple}  # Casillas de verificación
        help_texts = {"nombre": "Ej.: Camioneta, Grúa horquilla, Camión pluma."}  # Ayuda

    # Solo aparecen documentos vigentes (más los que ya tenía marcados).
    # ¿POR QUÉ ASÍ? Se muestran los documentos vigentes MÁS los que ya exigía: si un documento se desactivó, no
    # desaparece silenciosamente de los tipos que lo exigían al editar.
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)  # Arma el formulario
        vigentes = Q(activo=True)  # Documentos vigentes...
        if self.instance.pk:  # Si se edita...
            vigentes |= Q(pk__in=self.instance.documentos_exigidos.values("pk"))  # ...más los que ya exigía
        self.fields["documentos_exigidos"].queryset = TipoDocumento.objects.filter(vigentes)  # Lista de documentos
        # Ayuda
        self.fields["documentos_exigidos"].help_text = (
            "Documentos que deben estar aprobados y vigentes para asignar un equipo de este tipo.")


# Filtros de la página de AUDITORÍA.
# ¿POR QUÉ ASÍ? Filtros opcionales por texto, usuario, operación y fechas: la auditoría crece mucho y sin filtros no
# se encuentra nada.
class AuditoriaFiltroForm(forms.Form):
    # Texto a buscar
    q = forms.CharField(label="Buscar", required=False,
                        widget=forms.TextInput(attrs={"placeholder": "Equipo, OT, cuenta o detalle"}))
    # Filtro por usuario
    usuario = forms.ModelChoiceField(label="Usuario", queryset=User.objects.order_by("username"), required=False,
                                     empty_label="Todos")
    operacion = forms.ChoiceField(label="Operación", required=False)  # Filtro por operación
    desde = forms.DateField(label="Desde", required=False, widget=FechaInput())  # Desde
    hasta = forms.DateField(label="Hasta", required=False, widget=FechaInput())  # Hasta

    # La lista de operaciones se arma con las que existen en la auditoría.
    # ¿POR QUÉ ASÍ? Las operaciones del filtro se leen de la propia auditoría (distinct): si se agrega una operación
    # nueva, aparece sola en el filtro sin editar el código. El import va dentro del método para evitar importaciones
    # circulares.
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)  # Arma el formulario
        from .models import RegistroAuditoria  # Tabla de auditoría
        # Operaciones distintas registradas
        ops = RegistroAuditoria.objects.order_by("operacion").values_list("operacion", flat=True).distinct()
        self.fields["operacion"].choices = [("", "Todas")] + [(o, o) for o in ops]  # Opciones del filtro


# v2.3: AVISO ESCRITO POR UN USUARIO (cualquier rol puede enviar uno).
# ¿POR QUÉ ASÍ? El destino se elige con UNA opción (persona, faena o rol) y luego el desplegable que corresponde; así
# el mismo formulario sirve para avisar a alguien puntual, a toda una faena (contrato) o a todo un rol (ej. Bodega).
# Las listas se arman SEGÚN QUIÉN ESCRIBE (mínimo privilegio, como activos_visibles):
#   · el Operador solo puede escribir a SU faena, a personas de su faena y a los roles de apoyo (no al rol Operador
#     completo: eso sería escribir a operadores de otras faenas, que no debe conocer).
#   · los demás roles pueden escribir a cualquier persona activa, a cualquier faena vigente o a cualquier rol.
# Si alguien manipula el HTML y envía otro número, Django lo rechaza porque no está en el queryset (igual que en el
# reporte de entrega). El título y el texto tienen largo máximo para proteger la base y las pantallas.
# Alternativa descartada: un campo de texto libre con correos; permitiría escribir a cualquiera y no deja el aviso
# dentro del sistema.
class AvisoManualForm(forms.Form):
    DESTINOS = [("persona", "Una persona"), ("faena", "Una faena (contrato)"), ("rol", "Un rol completo")]

    destino = forms.ChoiceField(label="Enviar a", choices=DESTINOS, initial="persona", widget=forms.RadioSelect)
    usuario = forms.ModelChoiceField(label="Persona", queryset=User.objects.none(), required=False,
                                     empty_label="Seleccione una persona")
    contrato = forms.ModelChoiceField(label="Faena / contrato", queryset=Contrato.objects.none(), required=False,
                                      empty_label="Seleccione una faena")
    rol = forms.ChoiceField(label="Rol", required=False)
    titulo = forms.CharField(label="Asunto", max_length=150)
    texto = forms.CharField(label="Mensaje", max_length=1000, widget=forms.Textarea(attrs={"rows": 4}))

    # Al armar el formulario: recorta las listas según el rol de quien escribe.
    # ¿POR QUÉ ASÍ? Los querysets se arman AQUÍ (y no fijos en la clase) porque dependen de la persona con sesión.
    def __init__(self, *args, remitente=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.remitente = remitente  # Se guarda para excluirlo de los destinatarios
        es_operador = rol_de(remitente) == "Operador"  # El rol decide qué destinos puede elegir
        activos = User.objects.filter(is_active=True).exclude(pk=remitente.pk)  # Nunca a sí mismo
        if es_operador:
            mis_contratos = contratos_de(remitente)
            # Personas de su faena + personas de apoyo (cualquier rol que no sea Operador).
            self.fields["usuario"].queryset = activos.filter(
                Q(perfil__contratos__in=mis_contratos) | Q(groups__name__in=[r for r in ROLES if r != "Operador"])
                | Q(is_superuser=True)).distinct().order_by("first_name", "username")
            self.fields["contrato"].queryset = mis_contratos.filter(activo=True)
            roles = [r for r in ROLES if r != "Operador"]
        else:
            self.fields["usuario"].queryset = activos.order_by("first_name", "username")
            self.fields["contrato"].queryset = Contrato.objects.filter(activo=True)
            roles = list(ROLES)
        self.fields["usuario"].label_from_instance = lambda u: f"{u.get_full_name() or u.username} ({rol_de(u)})"
        self.fields["rol"].choices = [("", "Seleccione un rol")] + [(r, r) for r in roles]

    # ¿POR QUÉ ASÍ? El asunto es lo que se ve en la lista y en el correo: sin espacios sobrantes y con alguna letra.
    def clean_titulo(self):
        titulo = v.limpiar(self.cleaned_data.get("titulo"))
        if not re.search(r"[A-Za-zÁÉÍÓÚÑáéíóúñ]", titulo):  # Un asunto de solo números o signos no informa nada
            raise ValidationError("Escriba un asunto con palabras.")
        return titulo

    # ¿POR QUÉ ASÍ? Un mensaje de solo espacios cuenta como vacío (el largo máximo ya lo revisa max_length).
    def clean_texto(self):
        texto = (self.cleaned_data.get("texto") or "").strip()
        if not texto:
            raise ValidationError("Escriba el mensaje.")
        return texto

    # Exige el desplegable que corresponde al destino elegido (los otros dos se ignoran).
    # ¿POR QUÉ ASÍ? Los tres desplegables son required=False porque solo uno aplica; la regla «el del destino elegido
    # es obligatorio» cruza campos, por eso va en clean() y el error se pone junto al desplegable que falta.
    def clean(self):
        datos = super().clean()
        destino = datos.get("destino")
        campo = {"persona": "usuario", "faena": "contrato", "rol": "rol"}.get(destino)
        if campo and not datos.get(campo):
            self.add_error(campo, {"usuario": "Seleccione la persona.", "contrato": "Seleccione la faena.",
                                   "rol": "Seleccione el rol."}[campo])
        return datos

    # Personas que recibirán el aviso (sin el remitente: no se avisa a sí mismo).
    # ¿POR QUÉ ASÍ? Se calcula en el formulario (que ya validó el destino) y la vista solo la usa; para un rol se reutiliza
    # usuarios_con_rol(), la misma búsqueda de los avisos automáticos (solo cuentas activas, sin repetir).
    def destinatarios(self):
        d = self.cleaned_data
        if d["destino"] == "persona":
            qs = User.objects.filter(pk=d["usuario"].pk)
        elif d["destino"] == "faena":
            qs = User.objects.filter(is_active=True, perfil__contratos=d["contrato"])
        else:
            qs = usuarios_con_rol(d["rol"])
        return qs.exclude(pk=self.remitente.pk).distinct()

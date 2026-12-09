from .models import rol_de  # Función que devuelve el rol de un usuario


# ¿POR QUÉ ASÍ? Context processor: agrega el rol y los avisos sin leer a TODAS las plantillas automáticamente (menú y
# campana de avisos).
# Alternativa descartada: pasar esos datos a mano en cada render(); bastaba olvidarlo en una vista para que el menú se
# viera mal.
def rol_usuario(request):
    """Expone el rol y la cantidad de avisos sin leer a todas las plantillas (menú y panel)."""
    if request.user.is_authenticated:  # Solo si inició sesión
        # Rol y avisos sin leer quedan disponibles en todas las plantillas
        return {"rol_usuario": rol_de(request.user),
                "avisos_sin_leer": request.user.avisos.filter(leido=False).count()}
    return {}  # Sin sesión: nada

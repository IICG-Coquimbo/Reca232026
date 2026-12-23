"""Context processor de notificaciones.

Expone las notificaciones recientes del usuario autenticado (se filtran por
correo, que coincide con destinatario de Notificacion).
"""

from apps.notificaciones.models import Notificacion


def notificaciones(request):
    if not request.user or not request.user.is_authenticated:
        return {"notificaciones": [], "notificaciones_no_leidas": 0}
    qs = Notificacion.objects.filter(destinatario=request.user.email).order_by(
        "-fecha"
    )
    no_leidas = qs.filter(enviada=False).count()
    return {
        "notificaciones": qs[:5],
        "notificaciones_no_leidas": no_leidas,
    }

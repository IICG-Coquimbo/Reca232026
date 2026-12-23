"""Servicios de notificaciones de Practicas IICG."""

from django.core.mail import send_mail
from django.conf import settings
from django.db.models import Q
from django.contrib.auth.models import User

from apps.notificaciones.models import Notificacion


def notificar(destinatarios, asunto, cuerpo, tipo, practica=None):
    """RF-26, RNF-05: para cada correo crea una Notificacion y envia el correo.

    Si el envio falla guarda enviada=False y el error, y NO interrumpe el flujo.
    """
    for correo in destinatarios:
        if not correo:
            continue
        try:
            send_mail(
                asunto,
                cuerpo,
                settings.DEFAULT_FROM_EMAIL,
                [correo],
                fail_silently=False,
            )
            enviada = True
            error = ""
        except Exception as exc:  # no interrumpe el flujo si falla el correo
            enviada = False
            error = str(exc)
        Notificacion.objects.create(
            practica=practica,
            destinatario=correo,
            asunto=asunto,
            cuerpo=cuerpo,
            tipo=tipo,
            enviada=enviada,
            error=error,
        )


def correos_con_permiso(codigo):
    """Correos de usuarios activos que tienen ese permiso (por grupo), sin repetir."""
    try:
        app_label, codename = codigo.split(".", 1)
    except ValueError:
        return []
    from django.contrib.auth.models import Permission

    try:
        permiso = Permission.objects.get(
            codename=codename, content_type__app_label=app_label
        )
    except Permission.DoesNotExist:
        return []
    usuarios = (
        User.objects.filter(is_active=True)
        .exclude(email="")
        .filter(
            Q(user_permissions=permiso)
            | Q(groups__permissions=permiso)
            | Q(is_superuser=True)
        )
        .distinct()
    )
    return list(usuarios.values_list("email", flat=True))

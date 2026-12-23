from django.conf import settings
from django.contrib.auth.models import User
from django.core.mail import send_mail

from .models import Notificacion


def notificar(destinatarios, asunto, cuerpo, tipo, practica=None):
    """RF-26, RNF-05: guarda una Notificacion y envia correo a cada destinatario.

    Si el envio falla se guarda enviada=False y el error, sin interrumpir
    el flujo.
    """
    for destinatario in destinatarios or []:
        if not destinatario:
            continue
        notificacion = Notificacion.objects.create(
            practica=practica,
            destinatario=destinatario,
            asunto=asunto,
            cuerpo=cuerpo,
            tipo=tipo,
        )
        try:
            enviados = send_mail(
                asunto,
                cuerpo,
                settings.DEFAULT_FROM_EMAIL,
                [destinatario],
                fail_silently=False,
            )
            if enviados:
                notificacion.enviada = True
            else:
                notificacion.enviada = False
                notificacion.error = "El correo no fue enviado."
        except Exception as exc:
            notificacion.enviada = False
            notificacion.error = str(exc)[:200]
        notificacion.save(update_fields=["enviada", "error"])


def correos_con_permiso(codigo):
    """RF-26: correos de usuarios activos que tienen el permiso, por grupo, sin repetir."""
    filtros = {"groups__permissions__codename": codigo}
    if "." in codigo:
        app_label, codename = codigo.split(".", 1)
        filtros = {
            "groups__permissions__codename": codename,
            "groups__permissions__content_type__app_label": app_label,
        }
    return list(
        User.objects.filter(is_active=True, **filtros)
        .exclude(email="")
        .values_list("email", flat=True)
        .distinct()
    )

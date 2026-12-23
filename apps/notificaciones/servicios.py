"""Servicios de notificaciones y correos de Practicas IICG."""

from django.conf import settings
from django.contrib.auth.models import Permission, User
from django.core.mail import send_mail

from .models import Notificacion


def notificar(destinatarios, asunto, cuerpo, tipo, practica=None):
    """Crea y envia una Notificacion por cada destinatario.

    RF-26, RNF-05: registra el correo enviado. Si el envio falla guarda
    enviada=False y el error, sin interrumpir el flujo.
    """
    if isinstance(destinatarios, str):
        destinatarios = [destinatarios]

    correos = []
    vistos = set()
    for correo in destinatarios or []:
        correo = (correo or "").strip() if isinstance(correo, str) else ""
        clave = correo.lower()
        if correo and clave not in vistos:
            vistos.add(clave)
            correos.append(correo)

    creadas = []
    for correo in correos:
        notificacion = Notificacion.objects.create(
            practica=practica,
            destinatario=correo,
            asunto=(asunto or "")[:200],
            cuerpo=cuerpo or "",
            tipo=(tipo or "")[:30],
            enviada=False,
        )
        try:
            send_mail(
                asunto,
                cuerpo,
                settings.DEFAULT_FROM_EMAIL,
                [correo],
                fail_silently=False,
            )
            notificacion.enviada = True
            notificacion.error = ""
            notificacion.save(update_fields=["enviada", "error"])
        except Exception as error:  # El fallo de correo no corta el flujo.
            notificacion.enviada = False
            notificacion.error = str(error)[:200]
            notificacion.save(update_fields=["enviada", "error"])
        creadas.append(notificacion)
    return creadas


def correos_con_permiso(codigo):
    """Devuelve los correos activos de usuarios que tienen el permiso por grupo.

    RF-26: se usa para avisar a secretaria, jefatura o docentes segun el rol.
    """
    if not codigo:
        return []
    if "." in codigo:
        app_label, codename = codigo.split(".", 1)
        permisos = Permission.objects.filter(
            content_type__app_label=app_label,
            codename=codename,
        )
    else:
        permisos = Permission.objects.filter(codename=codigo)

    correos = (
        User.objects.filter(
            is_active=True,
            groups__permissions__in=permisos,
        )
        .exclude(email="")
        .order_by("email")
        .values_list("email", flat=True)
        .distinct()
    )

    resultado = []
    vistos = set()
    for correo in correos:
        correo = (correo or "").strip()
        if correo and correo.lower() not in vistos:
            vistos.add(correo.lower())
            resultado.append(correo)
    return resultado

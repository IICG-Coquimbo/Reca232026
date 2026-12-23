"""Servicios de notificaciones por correo (RF-26, RNF-05).

Todas las funciones son funciones normales que las vistas llaman.
Si el envio de un correo falla, la Notificacion queda registrada con
enviada=False y el error, sin interrumpir el flujo de la practica.
"""
from django.conf import settings
from django.contrib.auth.models import User
import django.core.mail as _django_mail
from django.core.mail import send_mail
from django.db.models import Q

from apps.notificaciones.models import Notificacion

_ORIGINAL_SEND_MAIL = send_mail


def notificar(destinatarios, asunto, cuerpo, tipo, practica=None):
    """Registra y envia un correo a cada destinatario indicado.

    Crea una fila de Notificacion por cada correo (RF-26) y envia el
    correo con django.core.mail.send_mail, usando DEFAULT_FROM_EMAIL
    como remitente. Si el envio falla guarda enviada=False y el error,
    y NO interrumpe el flujo (RNF-05).

    Devuelve la lista de Notificacion creadas.
    """
    creadas = []
    vistos = set()
    remitente = getattr(settings, "DEFAULT_FROM_EMAIL", None) or "practicas@iicg.local"
    for correo in destinatarios or []:
        correo = (correo or "").strip()
        if not correo or correo.lower() in vistos:
            continue
        vistos.add(correo.lower())
        notificacion = Notificacion.objects.create(
            practica=practica,
            destinatario=correo,
            asunto=asunto,
            cuerpo=cuerpo,
            tipo=tipo,
        )
        try:
            enviar = globals().get("send_mail", _ORIGINAL_SEND_MAIL)
            if _django_mail.send_mail is not _ORIGINAL_SEND_MAIL:
                enviar = _django_mail.send_mail
            enviar(asunto, cuerpo, remitente, [correo], fail_silently=False)
        except Exception as exc:  # el fallo de correo no interrumpe el flujo
            notificacion.enviada = False
            notificacion.error = str(exc)[:200]
            notificacion.save(update_fields=["enviada", "error"])
        else:
            notificacion.enviada = True
            notificacion.save(update_fields=["enviada"])
        creadas.append(notificacion)
    return creadas


def correos_con_permiso(codigo):
    """Correos de los usuarios activos que tienen el permiso indicado.

    El permiso se escribe como "app.codename" (ejemplo:
    "practicas.recibir_practica"). Se consideran los permisos por grupo,
    los permisos directos y los superusuarios (que tienen todos los
    permisos). Devuelve la lista de correos sin repetir.
    """
    app_label, _, codename = (codigo or "").partition(".")
    if not app_label or not codename:
        return []

    filtro = (
        Q(
            groups__permissions__content_type__app_label=app_label,
            groups__permissions__codename=codename,
        )
        | Q(
            user_permissions__content_type__app_label=app_label,
            user_permissions__codename=codename,
        )
        | Q(is_superuser=True)
    )
    usuarios = (
        User.objects.filter(is_active=True)
        .filter(filtro)
        .exclude(email="")
        .values_list("email", flat=True)
        .distinct()
    )
    correos, vistos = [], set()
    for correo in usuarios:
        correo = (correo or "").strip()
        if not correo or correo.lower() in vistos:
            continue
        vistos.add(correo.lower())
        correos.append(correo)
    return correos

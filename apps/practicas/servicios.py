"""Servicios de la logica de negocio de Practicas IICG."""

from datetime import date, datetime, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Avg, Count, Q, Sum
from django.utils import timezone

from apps.cuentas.models import PerfilUsuario
from apps.evaluaciones.models import (
    EvaluacionInforme,
    EvaluacionSupervisor,
    IndicadorRubrica,
    PuntajeIndicador,
    Rubrica,
)
from apps.notificaciones.servicios import correos_con_permiso, notificar
from apps.organizaciones.models import Empresa, Supervisor

from .lectores import coinciden_fechas, leer_formulario, leer_plan
from .models import (
    BitacoraSemana,
    Documento,
    Estado,
    HistorialEtapa,
    ItemPlan,
    PlanPractica,
    Practica,
    ProcesoAcademico,
)

ETAPA_DE_ESTADO = {
    "borrador": 2,
    "enviada": 2,
    "en_revision": 3,
    "con_observaciones": 3,
    "rechazada": 3,
    "cancelada": 3,
    "aprobada": 3,
    "autorizada": 3,
    "en_desarrollo": 4,
    "termino_notificado": 5,
    "informe_recibido": 6,
    "en_evaluacion": 6,
    "informe_pendiente": 6,
    "reprobada": 6,
    "finalizada": 7,
}

TRANSICIONES = {
    "borrador": {"enviada"},
    "enviada": {"en_revision"},
    "en_revision": {"aprobada", "con_observaciones", "rechazada"},
    "con_observaciones": {"enviada", "cancelada"},
    "aprobada": {"autorizada"},
    "autorizada": {"en_desarrollo"},
    "en_desarrollo": {"termino_notificado"},
    "termino_notificado": {"informe_recibido"},
    "informe_recibido": {"en_evaluacion", "reprobada"},
    "en_evaluacion": {"informe_pendiente", "finalizada", "reprobada"},
    "informe_pendiente": {"en_evaluacion", "reprobada"},
}

MAX_ARCHIVO = 10 * 1024 * 1024
TIPOS_WORD = {Documento.Tipo.FORMULARIO, Documento.Tipo.PLAN}


def dias_habiles_despues(fecha, n):
    """Suma n dias habiles (lunes a viernes) a una fecha.

    RF-06: no se consideran feriados.
    """
    fecha = fecha or timezone.localdate()
    n = int(n or 0)
    if n <= 0:
        return fecha
    dias = 0
    while dias < n:
        fecha = fecha + timedelta(days=1)
        if fecha.weekday() < 5:
            dias += 1
    return fecha


@transaction.atomic
def registrar_estado(practica, nuevo_estado, usuario=None, comentario=""):
    """Cambia el estado de una practica y registra el historial.

    RNF-03: toda transicion debe estar permitida en TRANSICIONES y queda en
    HistorialEtapa con usuario, fecha y comentario.
    """
    estado_actual = str(practica.estado)
    nuevo_estado = str(nuevo_estado)
    permitidos = TRANSICIONES.get(estado_actual, set())
    if nuevo_estado not in permitidos:
        raise ValidationError(
            f"No se puede cambiar una practica de «{estado_actual}» a «{nuevo_estado}»."
        )
    practica.estado = nuevo_estado
    practica.save(update_fields=["estado"])
    return HistorialEtapa.objects.create(
        practica=practica,
        estado=nuevo_estado,
        comentario=comentario or "",
        usuario=usuario,
    )


def _validar_archivo(tipo, archivo):
    """Valida tipo, extension, contenido PDF y tamano de un documento."""
    if not archivo:
        raise ValidationError("Debe adjuntar un archivo.")
    try:
        tipo = str(tipo)
    except Exception as error:
        raise ValidationError("Tipo de documento invalido.") from error
    if tipo not in Documento.Tipo.values:
        raise ValidationError("Tipo de documento invalido.")

    nombre = (getattr(archivo, "name", "") or "").lower()
    if (getattr(archivo, "size", 0) or 0) > MAX_ARCHIVO:
        raise ValidationError("El archivo supera el maximo de 10 MB.")

    if tipo in TIPOS_WORD:
        if not nombre.endswith(".docx"):
            raise ValidationError(
                "El formulario y el plan deben ser documentos Word (.docx)."
            )
        return

    if tipo == Documento.Tipo.ANEXOS:
        if nombre.endswith(".pdf"):
            _exigir_pdf(archivo)
            return
        if nombre.endswith(".zip"):
            return
        raise ValidationError("Los anexos deben ser archivos PDF o ZIP (.pdf o .zip).")

    if not nombre.endswith(".pdf"):
        raise ValidationError("Este documento debe ser un archivo PDF (.pdf).")
    _exigir_pdf(archivo)


def _exigir_pdf(archivo):
    """Comprueba que el archivo comience con la cabecera %PDF-."""
    try:
        archivo.seek(0)
        cabecera = archivo.read(5)
        archivo.seek(0)
    except Exception as error:
        raise ValidationError("No se pudo leer el archivo PDF.") from error
    if cabecera != b"%PDF-":
        raise ValidationError("El archivo no es un PDF valido.")


@transaction.atomic
def adjuntar_documento(practica, tipo, archivo, usuario):
    """Valida y adjunta un documento a la practica con la siguiente version.

    RNF-01: maximo 10 MB; Word para formulario/plan, PDF para los demas y
    PDF/ZIP para anexos. Version = cantidad del mismo tipo + 1.
    """
    _validar_archivo(tipo, archivo)
    archivo.seek(0)
    version = Documento.objects.filter(practica=practica, tipo=str(tipo)).count() + 1
    return Documento.objects.create(
        practica=practica,
        tipo=str(tipo),
        archivo=archivo,
        version=version,
        subido_por=usuario,
    )


def _completar_perfil(usuario, datos_estudiante):
    """Crea o completa los campos vacios del PerfilUsuario."""
    valores = {
        "rut": (datos_estudiante.get("rut") or "").strip(),
        "telefono": (datos_estudiante.get("telefono") or "").strip(),
        "anio_ingreso": datos_estudiante.get("anio_ingreso"),
        "nivel_estudios": (datos_estudiante.get("nivel_estudios") or "").strip(),
    }
    perfil, creado = PerfilUsuario.objects.get_or_create(
        usuario=usuario,
        defaults=valores,
    )
    if creado:
        return perfil
    cambios = []
    for campo, valor in valores.items():
        actual = getattr(perfil, campo)
        if valor not in (None, "") and actual in (None, ""):
            setattr(perfil, campo, valor)
            cambios.append(campo)
    if cambios:
        perfil.save(update_fields=cambios)
    return perfil


@transaction.atomic
def importar_formulario(usuario, archivo):
    """Lee el formulario Word y crea o actualiza el borrador de la practica.

    RF-03, RNF-07: exige practicas.add_practica; crea/actualiza empresa,
    supervisor y practica con el proceso activo; completa el perfil si esta
    vacio; guarda el Word como documento y devuelve (practica, avisos).
    """
    if not usuario or not usuario.has_perm("practicas.add_practica"):
        raise ValidationError("No tiene permiso para importar formularios.")

    _validar_archivo(Documento.Tipo.FORMULARIO, archivo)
    archivo.seek(0)
    try:
        datos, avisos = leer_formulario(archivo)
    except Exception as error:
        raise ValidationError(f"No se pudo leer el formulario: {error}") from error
    finally:
        archivo.seek(0)

    empresa_datos = datos.get("empresa") or {}
    supervisor_datos = datos.get("supervisor") or {}
    estudiante_datos = datos.get("estudiante") or {}
    practica_datos = datos.get("practica") or {}

    if not (empresa_datos.get("rut") or "").strip():
        raise ValidationError("Falta el RUT de la empresa en el formulario.")
    if not (supervisor_datos.get("correo") or "").strip():
        raise ValidationError("Falta el correo del supervisor en el formulario.")

    proceso = ProcesoAcademico.objects.filter(activo=True).order_by("-pk").first()
    if proceso is None:
        raise ValidationError("No hay un proceso academico activo.")

    empresa, _ = Empresa.objects.get_or_create(
        rut=(empresa_datos.get("rut") or "").strip(),
        defaults={
            "nombre": empresa_datos.get("nombre") or "",
            "direccion": empresa_datos.get("direccion") or "",
            "telefono": empresa_datos.get("telefono") or "",
            "actividad": empresa_datos.get("actividad") or "",
            "actividad_otra": (
                empresa_datos.get("actividad_otro")
                or empresa_datos.get("actividad_otra")
                or ""
            ),
            "trabajadores": empresa_datos.get("trabajadores") or "",
            "ventas": empresa_datos.get("ventas") or "",
            "naturaleza": empresa_datos.get("naturaleza") or "",
        },
    )
    supervisor, _ = Supervisor.objects.get_or_create(
        empresa=empresa,
        correo=(supervisor_datos.get("correo") or "").strip(),
        defaults={
            "nombre": supervisor_datos.get("nombre") or "",
            "cargo": supervisor_datos.get("cargo") or "",
            "area": supervisor_datos.get("area") or "",
            "telefono": supervisor_datos.get("telefono") or "",
        },
    )

    practica = (
        Practica.objects.filter(estudiante=usuario, estado=Estado.BORRADOR)
        .order_by("-creada", "-pk")
        .first()
    )
    if practica is None:
        practica = Practica(estudiante=usuario, estado=Estado.BORRADOR)

    practica.proceso = proceso
    practica.empresa = empresa
    practica.supervisor = supervisor
    practica.como_consiguio = practica_datos.get("como_consiguio") or ""
    practica.como_consiguio_otro = practica_datos.get("como_consiguio_otro") or ""
    practica.modalidad = practica_datos.get("modalidad") or ""
    practica.supervision_remota = practica_datos.get("supervision_remota") or ""
    practica.plataforma = practica_datos.get("plataforma") or ""
    practica.fecha_inicio = practica_datos.get("fecha_inicio")
    practica.fecha_termino = practica_datos.get("fecha_termino")
    practica.total_horas = practica_datos.get("total_horas")
    practica.dias_trabajo = practica_datos.get("dias_trabajo") or ""
    practica.horario = practica_datos.get("horario") or ""
    practica.colacion = practica_datos.get("colacion") or ""
    practica.save()

    _completar_perfil(usuario, estudiante_datos)
    adjuntar_documento(practica, Documento.Tipo.FORMULARIO, archivo, usuario)
    return practica, avisos


@transaction.atomic
def importar_plan(practica, archivo, usuario):
    """Lee un Plan de Practica Word, reemplaza el plan y guarda el archivo.

    RF-04: exige estado borrador o con_observaciones. Devuelve los avisos
    del lector y los de coincidencia de fechas/horas con la practica.
    """
    if practica.estado not in (Estado.BORRADOR, Estado.CON_OBSERVACIONES):
        raise ValidationError(
            "Solo se puede importar el plan en estado borrador o con observaciones."
        )
    _validar_archivo(Documento.Tipo.PLAN, archivo)
    archivo.seek(0)
    try:
        datos, avisos = leer_plan(archivo)
    except Exception as error:
        raise ValidationError(f"No se pudo leer el plan: {error}") from error
    finally:
        archivo.seek(0)

    datos_practica = datos.get("practica") or {}
    plan, _ = PlanPractica.objects.update_or_create(
        practica=practica,
        defaults={
            "objetivo_general": datos.get("objetivo_general") or "",
            "software": datos.get("software") or "",
            "fecha_inicio": datos_practica.get("fecha_inicio"),
            "fecha_termino": datos_practica.get("fecha_termino"),
            "total_horas": datos_practica.get("total_horas"),
        },
    )
    plan.items.all().delete()

    items = []
    for objetivo in datos.get("objetivos") or []:
        items.append(
            ItemPlan(
                plan=plan,
                tipo=ItemPlan.Tipo.OBJETIVO,
                codigo=objetivo.get("codigo") or "",
                texto=objetivo.get("texto") or "",
            )
        )
    for actividad in datos.get("actividades") or []:
        items.append(
            ItemPlan(
                plan=plan,
                tipo=ItemPlan.Tipo.ACTIVIDAD,
                codigo=actividad.get("codigo") or "",
                texto=actividad.get("texto") or "",
            )
        )
    for producto in datos.get("productos") or []:
        items.append(
            ItemPlan(
                plan=plan,
                tipo=ItemPlan.Tipo.PRODUCTO,
                codigo=producto.get("codigo") or "",
                texto=producto.get("texto") or "",
            )
        )
    if items:
        ItemPlan.objects.bulk_create(items)

    avisos = list(avisos or [])
    avisos.extend(
        coinciden_fechas(
            {
                "practica": {
                    "fecha_inicio": practica.fecha_inicio,
                    "fecha_termino": practica.fecha_termino,
                    "total_horas": practica.total_horas,
                }
            },
            datos,
        )
    )
    adjuntar_documento(practica, Documento.Tipo.PLAN, archivo, usuario)
    return avisos


@transaction.atomic
def enviar_postulacion(practica, usuario):
    """Valida todos los requisitos y envia la postulacion a revision.

    RF-05, RF-06, RF-10: exige borrador/con_observaciones, pertenencia,
    plazos, anticipacion de dias habiles, horas minimas, plan completo,
    fechas coincidentes y documentos firmados. Notifica al estudiante y a
    quienes tienen recibir_practica.
    """
    if practica.estado not in (Estado.BORRADOR, Estado.CON_OBSERVACIONES):
        raise ValidationError(
            "Solo se puede enviar una practica en borrador o con observaciones."
        )
    if not usuario or practica.estudiante_id != usuario.pk:
        raise ValidationError("La practica no pertenece a este estudiante.")

    hoy = timezone.localdate()
    proceso = practica.proceso

    if hoy > proceso.fecha_limite_postulacion:
        raise ValidationError("El plazo de postulacion del proceso ya vencio.")
    if practica.estado == Estado.CON_OBSERVACIONES:
        if (
            not practica.fecha_limite_correccion
            or hoy > practica.fecha_limite_correccion
        ):
            raise ValidationError("El plazo para corregir las observaciones ya vencio.")

    if not practica.fecha_inicio:
        raise ValidationError("Falta la fecha de inicio de la practica.")
    fecha_minima = dias_habiles_despues(
        hoy, proceso.dias_habiles_anticipacion
    )
    if practica.fecha_inicio < fecha_minima:
        raise ValidationError(
            "La fecha de inicio debe ser al menos "
            f"{proceso.dias_habiles_anticipacion} dias habiles posterior a hoy."
        )

    if (
        not practica.fecha_termino
        or practica.fecha_termino <= practica.fecha_inicio
    ):
        raise ValidationError(
            "La fecha de termino debe ser posterior a la fecha de inicio."
        )
    if (
        practica.total_horas is None
        or practica.total_horas < proceso.horas_minimas
    ):
        raise ValidationError(
            f"La practica debe tener al menos {proceso.horas_minimas} horas."
        )

    try:
        plan = practica.plan
    except PlanPractica.DoesNotExist as error:
        raise ValidationError("Debe importar el Plan de Practica.") from error

    if not (plan.objetivo_general or "").strip():
        raise ValidationError("El plan debe tener un objetivo general.")
    objetivos = plan.items.filter(tipo=ItemPlan.Tipo.OBJETIVO).count()
    actividades = plan.items.filter(tipo=ItemPlan.Tipo.ACTIVIDAD).count()
    productos = plan.items.filter(tipo=ItemPlan.Tipo.PRODUCTO).count()
    if objetivos < 3:
        raise ValidationError("El plan debe tener al menos 3 objetivos especificos.")
    if actividades < 1:
        raise ValidationError("El plan debe tener al menos 1 actividad.")
    if productos < 1:
        raise ValidationError("El plan debe tener al menos 1 producto.")

    if (
        plan.fecha_inicio != practica.fecha_inicio
        or plan.fecha_termino != practica.fecha_termino
        or plan.total_horas != practica.total_horas
    ):
        raise ValidationError(
            "Las fechas y horas de la practica no coinciden con las del plan."
        )

    if not practica.documentos.filter(
        tipo=Documento.Tipo.FORMULARIO_FIRMADO
    ).exists():
        raise ValidationError("Falta el formulario firmado en PDF.")
    if not practica.documentos.filter(tipo=Documento.Tipo.PLAN_FIRMADO).exists():
        raise ValidationError("Falta el plan firmado en PDF.")

    practica.fecha_recepcion = hoy
    practica.save(update_fields=["fecha_recepcion"])
    registrar_estado(
        practica,
        Estado.ENVIADA,
        usuario=usuario,
        comentario="Postulacion enviada por el estudiante.",
    )

    destinatarios = [practica.estudiante.email] + correos_con_permiso(
        "practicas.recibir_practica"
    )
    cuerpo = (
        f"La postulacion de la practica de "
        f"{practica.estudiante.get_full_name() or practica.estudiante.username} "
        f"en {practica.empresa} fue enviada y queda pendiente de recepcion."
    )
    notificar(
        destinatarios,
        "Postulacion de practica enviada",
        cuerpo,
        "postulacion_enviada",
        practica,
    )
    return practica


@transaction.atomic
def recibir_practica(practica, usuario):
    """Registra la recepcion de una postulacion enviada.

    RF-08: enviada -> en_revision, fija 5 dias habiles de revision y avisa
    al estudiante.
    """
    if practica.estado != Estado.ENVIADA:
        raise ValidationError("Solo se pueden recibir practicas en estado enviada.")
    hoy = timezone.localdate()
    practica.fecha_limite_revision = dias_habiles_despues(hoy, 5)
    practica.save(update_fields=["fecha_limite_revision"])
    registrar_estado(
        practica,
        Estado.EN_REVISION,
        usuario=usuario,
        comentario="Recepcion registrada; derivada a revision.",
    )
    notificar(
        [practica.estudiante.email],
        "Postulacion recibida",
        (
            "Tu postulacion fue recibida y sera revisada. "
            f"Fecha limite de revision: "
            f"{practica.fecha_limite_revision.strftime('%d-%m-%Y')}."
        ),
        "practica_recibida",
        practica,
    )
    return practica


@transaction.atomic
def resolver_practica(practica, decision, comentario, usuario):
    """Resuelve la revision de una postulacion.

    RF-09, RF-10: decision aprobada, con_observaciones o rechazada; con
    observaciones exige comentario y fija 10 dias habiles de correccion.
    Envia correo al estudiante con el comentario.
    """
    decision = str(decision)
    if decision not in {"aprobada", "con_observaciones", "rechazada"}:
        raise ValidationError("Decision de revision invalida.")
    if practica.estado != Estado.EN_REVISION:
        raise ValidationError("Solo se pueden resolver practicas en revision.")
    comentario = (comentario or "").strip()
    if decision == "con_observaciones" and not comentario:
        raise ValidationError("Debe indicar un comentario para las observaciones.")

    if decision == "con_observaciones":
        practica.fecha_limite_correccion = dias_habiles_despues(
            timezone.localdate(), 10
        )
        practica.save(update_fields=["fecha_limite_correccion"])

    registrar_estado(
        practica,
        decision,
        usuario=usuario,
        comentario=comentario,
    )
    if decision == "con_observaciones":
        detalle = (
            "La postulacion fue observada. Corrige dentro del plazo. "
            f"Fecha limite de correccion: "
            f"{practica.fecha_limite_correccion.strftime('%d-%m-%Y')}.\n\n"
            f"Observaciones: {comentario}"
        )
    elif decision == "aprobada":
        detalle = (
            "La postulacion fue aprobada."
            + (f"\n\nComentario: {comentario}" if comentario else "")
        )
    else:
        detalle = (
            "La postulacion fue rechazada."
            + (f"\n\nComentario: {comentario}" if comentario else "")
        )
    notificar(
        [practica.estudiante.email],
        f"Resultado de revision: {decision.replace('_', ' ')}",
        detalle,
        f"postulacion_{decision}",
        practica,
    )
    return practica


@transaction.atomic
def enviar_carta(practica, archivo, usuario):
    """Adjunta la carta de aceptacion y compromiso y avisa al estudiante.

    RF-11: exige estado aprobada; guarda el documento tipo carta.
    """
    if practica.estado != Estado.APROBADA:
        raise ValidationError("Solo se puede enviar la carta a una practica aprobada.")
    documento = adjuntar_documento(practica, Documento.Tipo.CARTA, archivo, usuario)
    notificar(
        [practica.estudiante.email],
        "Carta de aceptacion y compromiso disponible",
        (
            "Secretaria adjunto la Carta de Aceptacion y Compromiso de tu practica. "
            "Ya puedes descargarla, firmarla con la empresa y subirla firmada."
        ),
        "carta_enviada",
        practica,
    )
    return documento


@transaction.atomic
def subir_carta_firmada(practica, archivo, usuario):
    """Adjunta la carta firmada por la empresa.

    RF-12: exige estado aprobada y que antes exista la carta enviada.
    """
    if practica.estado != Estado.APROBADA:
        raise ValidationError(
            "Solo se puede subir la carta firmada de una practica aprobada."
        )
    if not practica.documentos.filter(tipo=Documento.Tipo.CARTA).exists():
        raise ValidationError(
            "Primero debe estar disponible la carta de aceptacion y compromiso."
        )
    return adjuntar_documento(
        practica, Documento.Tipo.CARTA_FIRMADA, archivo, usuario
    )


@transaction.atomic
def autorizar_inicio(practica, usuario):
    """Autoriza el inicio de la practica.

    RF-12: exige estado aprobada, carta firmada recibida hasta la fecha de
    inicio y que hoy no supere la fecha de inicio.
    """
    if practica.estado != Estado.APROBADA:
        raise ValidationError("Solo se puede autorizar una practica aprobada.")
    if not practica.fecha_inicio:
        raise ValidationError("La practica no tiene fecha de inicio.")

    hoy = timezone.localdate()
    if hoy > practica.fecha_inicio:
        raise ValidationError(
            "No se puede autorizar el inicio porque la fecha de inicio ya paso."
        )

    documentos = practica.documentos.filter(tipo=Documento.Tipo.CARTA_FIRMADA)
    carta_valida = False
    for documento in documentos:
        fecha_documento = documento.fecha
        if timezone.is_aware(fecha_documento):
            fecha_documento = timezone.localtime(fecha_documento).date()
        else:
            fecha_documento = fecha_documento.date()
        if fecha_documento <= practica.fecha_inicio:
            carta_valida = True
            break
    if not carta_valida:
        raise ValidationError(
            "Falta la carta firmada recibida antes de la fecha de inicio."
        )

    registrar_estado(
        practica,
        Estado.AUTORIZADA,
        usuario=usuario,
        comentario="Inicio de la practica autorizado.",
    )
    notificar(
        [practica.estudiante.email],
        "Inicio de practica autorizado",
        (
            "El inicio de tu practica fue autorizado. "
            f"Puedes comenzar el {practica.fecha_inicio.strftime('%d-%m-%Y')}."
        ),
        "inicio_autorizado",
        practica,
    )
    return practica


def _dato(datos, clave, por_defecto=None):
    """Lee un campo de un dict o de un objeto."""
    if isinstance(datos, dict):
        return datos.get(clave, por_defecto)
    return getattr(datos, clave, por_defecto)


@transaction.atomic
def guardar_bitacora(practica, datos, usuario):
    """Crea o actualiza la bitacora de una semana.

    RF-13: exige estado autorizada o en_desarrollo, inicio no futuro,
    semana mayor que 0 y horas entre 1 y 60. Autorizada pasa a
    en_desarrollo.
    """
    if practica.estado not in (Estado.AUTORIZADA, Estado.EN_DESARROLLO):
        raise ValidationError(
            "La bitacora solo se puede registrar con la practica autorizada o en desarrollo."
        )
    hoy = timezone.localdate()
    if not practica.fecha_inicio or practica.fecha_inicio > hoy:
        raise ValidationError("La practica aun no ha iniciado.")

    try:
        semana = int(_dato(datos, "semana"))
    except (TypeError, ValueError) as error:
        raise ValidationError("La semana debe ser un numero entero.") from error
    if semana <= 0:
        raise ValidationError("La semana debe ser mayor que 0.")
    try:
        horas = int(_dato(datos, "horas"))
    except (TypeError, ValueError) as error:
        raise ValidationError("Las horas deben ser un numero entero.") from error
    if horas < 1 or horas > 60:
        raise ValidationError("Las horas deben estar entre 1 y 60.")

    fecha_inicio_semana = _dato(datos, "fecha_inicio_semana")
    if not fecha_inicio_semana:
        raise ValidationError("Falta la fecha de inicio de la semana.")
    actividades = _dato(datos, "actividades")
    if actividades is None or not str(actividades).strip():
        raise ValidationError("Faltan las actividades de la semana.")

    if practica.estado == Estado.AUTORIZADA:
        registrar_estado(
            practica,
            Estado.EN_DESARROLLO,
            usuario=usuario,
            comentario="Inicio del desarrollo de la practica.",
        )

    bitacora, _ = BitacoraSemana.objects.update_or_create(
        practica=practica,
        semana=semana,
        defaults={
            "fecha_inicio_semana": fecha_inicio_semana,
            "horas": horas,
            "actividades": actividades,
            "herramientas": _dato(datos, "herramientas") or "",
            "dificultades": _dato(datos, "dificultades") or "",
            "soluciones": _dato(datos, "soluciones") or "",
            "resultados": _dato(datos, "resultados") or "",
        },
    )
    return bitacora


@transaction.atomic
def notificar_termino(practica, usuario):
    """Notifica el termino de la practica y avisa a secretaria y estudiante.

    RF-14: exige en_desarrollo, hoy >= fecha_termino y horas de bitacora
    suficientes. Hasta 10 dias corridos de atraso se acepta; pasado ese
    plazo el historial dice "Notificado fuera de plazo".
    """
    if practica.estado != Estado.EN_DESARROLLO:
        raise ValidationError(
            "Solo se puede notificar el termino de una practica en desarrollo."
        )
    if not practica.fecha_termino:
        raise ValidationError("La practica no tiene fecha de termino.")
    hoy = timezone.localdate()
    if hoy < practica.fecha_termino:
        raise ValidationError("Aun no se cumple la fecha de termino de la practica.")

    total_horas = (
        practica.bitacoras.aggregate(total=Sum("horas"))["total"] or 0
    )
    if total_horas < practica.proceso.horas_minimas:
        raise ValidationError(
            f"La bitacora suma {total_horas} horas; se exigen al menos "
            f"{practica.proceso.horas_minimas} horas."
        )

    if hoy > practica.fecha_termino + timedelta(days=10):
        comentario = "Notificado fuera de plazo"
    else:
        comentario = "Termino de la practica notificado."

    practica.fecha_aviso_termino = hoy
    practica.save(update_fields=["fecha_aviso_termino"])
    registrar_estado(
        practica,
        Estado.TERMINO_NOTIFICADO,
        usuario=usuario,
        comentario=comentario,
    )

    destinatarios = [practica.estudiante.email] + correos_con_permiso(
        "practicas.gestionar_cierre"
    )
    notificar(
        destinatarios,
        "Termino de practica notificado",
        (
            f"Se notifico el termino de la practica de "
            f"{practica.estudiante.get_full_name() or practica.estudiante.username} "
            f"en {practica.empresa}."
        ),
        "termino_notificado",
        practica,
    )
    return practica


@transaction.atomic
def enviar_constancia(practica, archivo, usuario):
    """Adjunta la constancia de termino y avisa al estudiante.

    RF-15: exige estado termino_notificado; luego el estudiante sube la
    constancia firmada con adjuntar_documento.
    """
    if practica.estado != Estado.TERMINO_NOTIFICADO:
        raise ValidationError(
            "Solo se puede enviar la constancia con el termino notificado."
        )
    documento = adjuntar_documento(
        practica, Documento.Tipo.CONSTANCIA, archivo, usuario
    )
    notificar(
        [practica.estudiante.email],
        "Constancia de termino disponible",
        (
            "Secretaria adjunto la constancia de termino de tu practica. "
            "Debes subirla firmada por la empresa."
        ),
        "constancia_enviada",
        practica,
    )
    return documento


@transaction.atomic
def registrar_encuesta(practica, usuario):
    """Marca la encuesta de percepcion como respondida.

    RF-15: la encuesta se maneja como una marca de recepcion.
    """
    practica.encuesta_respondida = True
    practica.save(update_fields=["encuesta_respondida"])
    return practica


@transaction.atomic
def entregar_informe(practica, archivo, usuario, anexos=None):
    """Entrega o reenvia el informe de practica.

    RF-18, RF-23: primera entrega desde termino_notificado dentro de 30
    dias corridos; correccion desde informe_pendiente dentro del plazo,
    creando una segunda EvaluacionInforme en borrador para el mismo
    docente y rubrica.
    """
    if practica.estado not in (
        Estado.TERMINO_NOTIFICADO,
        Estado.INFORME_PENDIENTE,
    ):
        raise ValidationError(
            "Solo se puede entregar el informe con el termino notificado "
            "o con correcciones pendientes."
        )

    hoy = timezone.localdate()
    if practica.estado == Estado.TERMINO_NOTIFICADO:
        if not practica.fecha_termino:
            raise ValidationError("La practica no tiene fecha de termino.")
        limite = practica.fecha_termino + timedelta(days=30)
        if hoy > limite:
            raise ValidationError(
                "El plazo de 30 dias corridos para entregar el informe ya vencio."
            )

        adjuntar_documento(practica, Documento.Tipo.INFORME, archivo, usuario)
        if anexos:
            adjuntar_documento(practica, Documento.Tipo.ANEXOS, anexos, usuario)
        practica.fecha_entrega_informe = hoy
        practica.save(update_fields=["fecha_entrega_informe"])
        registrar_estado(
            practica,
            Estado.INFORME_RECIBIDO,
            usuario=usuario,
            comentario="Informe de practica entregado.",
        )
        return practica

    if (
        not practica.fecha_limite_correccion
        or hoy > practica.fecha_limite_correccion
    ):
        raise ValidationError(
            "El plazo para reenviar el informe corregido ya vencio."
        )

    evaluacion_anterior = (
        practica.evaluaciones_informe.filter(numero=1).order_by("-pk").first()
    )
    if evaluacion_anterior is None:
        raise ValidationError("No existe la evaluacion que origino las correcciones.")

    adjuntar_documento(practica, Documento.Tipo.INFORME, archivo, usuario)
    if anexos:
        adjuntar_documento(practica, Documento.Tipo.ANEXOS, anexos, usuario)

    nueva_evaluacion = EvaluacionInforme.objects.create(
        practica=practica,
        rubrica=evaluacion_anterior.rubrica,
        docente=evaluacion_anterior.docente,
        numero=2,
        estado=EvaluacionInforme.Estado.BORRADOR,
    )
    registrar_estado(
        practica,
        Estado.EN_EVALUACION,
        usuario=usuario,
        comentario="Informe corregido reenviado para segunda revision.",
    )
    notificar(
        [evaluacion_anterior.docente.email],
        "Informe corregido reenviado",
        (
            "El estudiante reenvio su informe corregido. "
            "Debe realizar la segunda evaluacion en la plataforma."
        ),
        "informe_corregido",
        practica,
    )
    return nueva_evaluacion


@transaction.atomic
def formalizar_recepcion(practica, usuario):
    """Formaliza la recepcion del informe y revisa la habilitacion.

    RF-19: exige informe_recibido; si hoy >= encuesta_desde, exige encuesta
    respondida. Luego llama a revisar_habilitacion.
    """
    if practica.estado != Estado.INFORME_RECIBIDO:
        raise ValidationError(
            "Solo se puede formalizar la recepcion de un informe recibido."
        )
    hoy = timezone.localdate()
    if (
        hoy >= practica.proceso.encuesta_desde
        and not practica.encuesta_respondida
    ):
        raise ValidationError(
            "La encuesta de percepcion debe estar respondida antes de formalizar."
        )

    practica.recepcion_formalizada = True
    practica.save(update_fields=["recepcion_formalizada"])
    return revisar_habilitacion(practica)


@transaction.atomic
def revisar_habilitacion(practica):
    """Revisa si la practica queda habilitada o reprobada por el supervisor.

    RF-19: si la recepcion esta formalizada y el supervisor ya respondio,
    una nota menor a la minima deja la practica reprobada y avisa al
    estudiante y a jefatura; en caso contrario queda habilitada. Si el
    supervisor aun no responde, no hace nada.
    """
    if not practica.recepcion_formalizada:
        return False
    evaluacion = EvaluacionSupervisor.objects.filter(
        practica=practica,
        respondida_en__isnull=False,
        nota__isnull=False,
    ).first()
    if evaluacion is None:
        return False

    if Decimal(evaluacion.nota) < Decimal(practica.proceso.nota_minima):
        if practica.estado == Estado.REPROBADA:
            return False
        registrar_estado(
            practica,
            Estado.REPROBADA,
            comentario=(
                "Evaluacion del supervisor con nota inferior a la nota minima."
            ),
        )
        destinatarios = [practica.estudiante.email] + correos_con_permiso(
            "practicas.resolver_practica"
        )
        notificar(
            destinatarios,
            "Practica reprobada por evaluacion del supervisor",
            (
                f"La evaluacion del supervisor obtuvo {evaluacion.nota:.1f}, "
                f"inferior a la nota minima {practica.proceso.nota_minima:.1f}. "
                "La practica queda reprobada."
            ),
            "practica_reprobada_supervisor",
            practica,
        )
        return False
    return True


@transaction.atomic
def asignar_docente(practica, docente, usuario):
    """Asigna un docente evaluador y crea la primera evaluacion en borrador.

    RF-21: exige informe_recibido, recepcion formalizada, supervisor
    aprobado, rubrica activa y permiso evaluar_informe del docente. Crea
    un PuntajeIndicador vacio por cada indicador y avisa a docente y
    estudiante.
    """
    if practica.estado != Estado.INFORME_RECIBIDO:
        raise ValidationError(
            "Solo se puede asignar docente a una practica con informe recibido."
        )
    if not practica.recepcion_formalizada:
        raise ValidationError(
            "Primero se debe formalizar la recepcion del informe."
        )

    evaluacion_supervisor = EvaluacionSupervisor.objects.filter(
        practica=practica,
        respondida_en__isnull=False,
        nota__isnull=False,
    ).first()
    if (
        evaluacion_supervisor is None
        or Decimal(evaluacion_supervisor.nota)
        < Decimal(practica.proceso.nota_minima)
    ):
        raise ValidationError(
            "El supervisor debe haber respondido con una nota igual o superior a la minima."
        )

    rubrica = Rubrica.objects.filter(activa=True).order_by("-creada", "-pk").first()
    if rubrica is None:
        raise ValidationError("No hay una rubrica activa para evaluar el informe.")

    if (
        not docente
        or not getattr(docente, "has_perm", None)
        or not docente.has_perm("practicas.evaluar_informe")
    ):
        raise ValidationError(
            "El docente seleccionado no tiene permiso para evaluar informes."
        )

    practica.docente = docente
    practica.save(update_fields=["docente"])
    evaluacion = EvaluacionInforme.objects.create(
        practica=practica,
        rubrica=rubrica,
        docente=docente,
        numero=1,
        estado=EvaluacionInforme.Estado.BORRADOR,
    )
    indicadores = IndicadorRubrica.objects.filter(
        seccion__rubrica=rubrica
    ).order_by("seccion__orden", "orden", "pk")
    PuntajeIndicador.objects.bulk_create(
        [
            PuntajeIndicador(
                evaluacion=evaluacion,
                indicador=indicador,
                puntaje=None,
            )
            for indicador in indicadores
        ]
    )
    registrar_estado(
        practica,
        Estado.EN_EVALUACION,
        usuario=usuario,
        comentario="Docente evaluador asignado.",
    )
    notificar(
        [docente.email, practica.estudiante.email],
        "Docente evaluador asignado",
        (
            f"Se asigno al docente "
            f"{docente.get_full_name() or docente.username} para evaluar el "
            f"informe de la practica de "
            f"{practica.estudiante.get_full_name() or practica.estudiante.username}."
        ),
        "docente_asignado",
        practica,
    )
    return evaluacion


@transaction.atomic
def procesar_plazos(hoy=None):
    """Cancela plazos vencidos y envia recordatorios de vencimientos.

    RF-27: con_observaciones vencida pasa a cancelada; informe_pendiente
    vencida pasa a reprobada; envia recordatorios por correos proximos.
    Devuelve {"canceladas": n, "recordadas": n}.
    """
    if hoy is None:
        hoy = timezone.localdate()
    elif isinstance(hoy, datetime):
        hoy = hoy.date()

    canceladas = 0
    recordadas = 0

    vencidas_observaciones = Practica.objects.filter(
        estado=Estado.CON_OBSERVACIONES,
        fecha_limite_correccion__lt=hoy,
    )
    for practica in vencidas_observaciones:
        registrar_estado(
            practica,
            Estado.CANCELADA,
            comentario="Plazo de correccion vencido.",
        )
        canceladas += 1

    vencidas_informe = Practica.objects.filter(
        estado=Estado.INFORME_PENDIENTE,
        fecha_limite_correccion__lt=hoy,
    )
    for practica in vencidas_informe:
        registrar_estado(
            practica,
            Estado.REPROBADA,
            comentario="Plazo de correccion del informe vencido.",
        )
        canceladas += 1

    limite_recordatorio = hoy + timedelta(days=2)
    por_corregir = Practica.objects.filter(
        estado__in=[Estado.CON_OBSERVACIONES, Estado.INFORME_PENDIENTE],
        fecha_limite_correccion__gte=hoy,
        fecha_limite_correccion__lte=limite_recordatorio,
    )
    for practica in por_corregir:
        dias = (practica.fecha_limite_correccion - hoy).days
        notificar(
            [practica.estudiante.email],
            "Recordatorio: plazo de correccion proximo",
            (
                f"Quedan {dias} dia(s) para el plazo de correccion de tu practica "
                f"({practica.fecha_limite_correccion.strftime('%d-%m-%Y')})."
            ),
            "recordatorio_correccion",
            practica,
        )
        recordadas += 1

    sin_notificar_termino = Practica.objects.filter(
        estado=Estado.EN_DESARROLLO,
        fecha_termino__lte=hoy - timedelta(days=8),
    )
    for practica in sin_notificar_termino:
        notificar(
            [practica.estudiante.email],
            "Recordatorio: notifique el termino de su practica",
            (
                "Han pasado 8 o mas dias desde la fecha de termino y aun no "
                "notificas el termino de tu practica."
            ),
            "recordatorio_termino",
            practica,
        )
        recordadas += 1

    por_entregar_informe = Practica.objects.filter(
        estado=Estado.TERMINO_NOTIFICADO,
        fecha_termino__gte=hoy - timedelta(days=30),
        fecha_termino__lte=hoy - timedelta(days=25),
    )
    for practica in por_entregar_informe:
        limite = practica.fecha_termino + timedelta(days=30)
        dias = (limite - hoy).days
        notificar(
            [practica.estudiante.email],
            "Recordatorio: plazo de entrega del informe",
            (
                f"Quedan {dias} dia(s) para entregar tu informe de practica "
                f"({limite.strftime('%d-%m-%Y')})."
            ),
            "recordatorio_informe",
            practica,
        )
        recordadas += 1

    return {"canceladas": canceladas, "recordadas": recordadas}


@transaction.atomic
def registrar_banner(practica, usuario):
    """Marca la practica como registrada en Banner.

    RF-24: solo se permite cuando la practica esta finalizada.
    """
    if practica.estado != Estado.FINALIZADA:
        raise ValidationError(
            "Solo se puede registrar en Banner una practica finalizada."
        )
    practica.registrada_en_banner = True
    practica.save(update_fields=["registrada_en_banner"])
    return practica


def resumen_por_etapa():
    """Cantidad de practicas por etapa y estado.

    RF-25: devuelve un diccionario con las 7 etapas (1 a 7) y, dentro de
    cada una, la cantidad de practicas por estado.
    """
    resumen = {
        etapa: {
            estado.value: 0
            for estado in Estado
            if ETAPA_DE_ESTADO.get(estado.value) == etapa
        }
        for etapa in range(1, 8)
    }
    filas = Practica.objects.values("estado").annotate(total=Count("pk"))
    for fila in filas:
        etapa = ETAPA_DE_ESTADO.get(fila["estado"])
        if etapa:
            resumen[etapa][fila["estado"]] = fila["total"]
    return resumen


def plazos_por_vencer(dias=3):
    """Practicas con un plazo de correccion o revision dentro de esos dias.

    RF-25: incluye los plazos de hoy hasta hoy + dias.
    """
    hoy = timezone.localdate()
    limite = hoy + timedelta(days=int(dias))
    return (
        Practica.objects.filter(
            Q(
                fecha_limite_revision__gte=hoy,
                fecha_limite_revision__lte=limite,
            )
            | Q(
                fecha_limite_correccion__gte=hoy,
                fecha_limite_correccion__lte=limite,
            )
        )
        .select_related("estudiante", "empresa", "proceso")
        .order_by("pk")
    )


def carga_docentes():
    """Evaluaciones en borrador agrupadas por docente.

    RF-25: devuelve filas con el docente y su cantidad de evaluaciones en
    borrador, ordenadas de mayor a menor carga.
    """
    return (
        EvaluacionInforme.objects.filter(
            estado=EvaluacionInforme.Estado.BORRADOR
        )
        .values(
            "docente",
            "docente__username",
            "docente__first_name",
            "docente__last_name",
        )
        .annotate(total=Count("pk"))
        .order_by("-total", "docente__username")
    )


def promedio_notas():
    """Promedio de nota_final de las practicas finalizadas.

    RF-25: devuelve None si no hay practicas finalizadas con nota.
    """
    return (
        Practica.objects.filter(
            estado=Estado.FINALIZADA,
            nota_final__isnull=False,
        ).aggregate(promedio=Avg("nota_final"))["promedio"]
    )

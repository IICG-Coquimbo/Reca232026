"""Logica de flujo de las practicas (docs/reglas_flujo.md).

Funciones normales (no vistas) que implementan las transiciones de
estado, validaciones, plazos, notificaciones y reportes. Cada funcion
que toca varias tablas usa transaction.atomic(). Si una regla no se
cumple se lanza ValidationError con un mensaje en espanol.
"""
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Avg, Count, Q, Sum
from django.utils import timezone

from apps.cuentas.models import PerfilUsuario
from apps.notificaciones.servicios import correos_con_permiso, notificar
from apps.organizaciones.models import Empresa, Supervisor
from apps.practicas.lectores import coinciden_fechas, leer_formulario, leer_plan
from apps.practicas.models import (
    BitacoraSemana,
    Documento,
    Estado,
    HistorialEtapa,
    ItemPlan,
    PlanPractica,
    Practica,
    ProcesoAcademico,
)

# Etapas de la practica: numero de etapa -> nombre legible
NOMBRES_ETAPA = {
    1: "Preparación",
    2: "Documentación",
    3: "Revisión",
    4: "Desarrollo",
    5: "Término",
    6: "Informe",
    7: "Cierre",
}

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
    "borrador": ["enviada"],
    "enviada": ["en_revision"],
    "en_revision": ["aprobada", "con_observaciones", "rechazada"],
    "con_observaciones": ["enviada", "cancelada"],
    "aprobada": ["autorizada"],
    "autorizada": ["en_desarrollo"],
    "en_desarrollo": ["termino_notificado"],
    "termino_notificado": ["informe_recibido"],
    "informe_recibido": ["en_evaluacion", "reprobada"],
    "en_evaluacion": ["informe_pendiente", "finalizada", "reprobada"],
    "informe_pendiente": ["en_evaluacion", "reprobada"],
    "rechazada": [],
    "cancelada": [],
    "reprobada": [],
    "finalizada": [],
}

MAX_ARCHIVO = 10 * 1024 * 1024  # 10 MB (RNF-01)


def _valor(estado):
    """Devuelve el valor plano de un TextChoices o del texto recibido."""
    return getattr(estado, "value", estado)


def _usuario_para_historial(usuario):
    if usuario is not None and getattr(usuario, "is_authenticated", False):
        return usuario
    return None


def _reset_archivo(archivo):
    try:
        archivo.seek(0)
    except Exception:
        pass


def _cabecera(archivo, n=5):
    _reset_archivo(archivo)
    try:
        datos = archivo.read(n)
    except Exception:
        datos = b""
    _reset_archivo(archivo)
    if isinstance(datos, str):
        datos = datos.encode("latin-1", "ignore")
    return datos or b""


def _validar_tamano(archivo):
    tamano = getattr(archivo, "size", None)
    if tamano is not None and tamano > MAX_ARCHIVO:
        raise ValidationError("El archivo supera el tamaño máximo de 10 MB.")


def _validar_docx(archivo):
    _validar_tamano(archivo)
    nombre = (getattr(archivo, "name", "") or "").lower()
    if not nombre.endswith(".docx"):
        raise ValidationError("El documento debe ser un archivo Word (.docx).")


def dias_habiles_despues(fecha, n):
    """Fecha que resulta de sumar n dias habiles (lunes a viernes)."""
    actual = fecha
    restantes = int(n or 0)
    while restantes > 0:
        actual = actual + timedelta(days=1)
        if actual.weekday() < 5:  # lunes a viernes
            restantes -= 1
    return actual


@transaction.atomic
def registrar_estado(practica, nuevo_estado, usuario=None, comentario=""):
    """Cambia el estado de la practica y registra HistorialEtapa (RNF-03).

    Valida la transicion con TRANSICIONES; cualquier transicion no
    permitida lanza ValidationError.
    """
    nuevo = _valor(nuevo_estado)
    actual = _valor(practica.estado)
    if nuevo not in TRANSICIONES.get(actual, []):
        raise ValidationError(
            f"No se puede cambiar el estado de «{actual}» a «{nuevo}»."
        )
    practica.estado = nuevo
    practica.save(update_fields=["estado"])
    return HistorialEtapa.objects.create(
        practica=practica,
        estado=nuevo,
        comentario=comentario or "",
        usuario=_usuario_para_historial(usuario),
    )


@transaction.atomic
def adjuntar_documento(practica, tipo, archivo, usuario):
    """Adjunta un documento validando tipo y tamano (RNF-01)."""
    tipo_val = _valor(tipo)
    if tipo_val not in Documento.Tipo.values:
        raise ValidationError("Tipo de documento no válido.")
    if archivo is None:
        raise ValidationError("Debe adjuntar un archivo.")
    _validar_tamano(archivo)
    nombre = (getattr(archivo, "name", "") or "").lower()

    if tipo_val in (Documento.Tipo.FORMULARIO, Documento.Tipo.PLAN):
        if not nombre.endswith(".docx"):
            raise ValidationError(
                "El formulario y el plan deben ser archivos Word (.docx)."
            )
    elif tipo_val == Documento.Tipo.ANEXOS:
        if nombre.endswith(".pdf"):
            if not _cabecera(archivo).startswith(b"%PDF-"):
                raise ValidationError(
                    "El archivo PDF no es válido (debe comenzar con %PDF-)."
                )
        elif nombre.endswith(".zip"):
            _reset_archivo(archivo)
        else:
            raise ValidationError("Los anexos deben ser archivos .pdf o .zip.")
    else:
        if not nombre.endswith(".pdf"):
            raise ValidationError("El documento debe ser un archivo PDF (.pdf).")
        if not _cabecera(archivo).startswith(b"%PDF-"):
            raise ValidationError(
                "El archivo PDF no es válido (debe comenzar con %PDF-)."
            )

    _reset_archivo(archivo)
    version = practica.documentos.filter(tipo=tipo_val).count() + 1
    return Documento.objects.create(
        practica=practica,
        tipo=tipo_val,
        archivo=archivo,
        version=version,
        subido_por=_usuario_para_historial(usuario),
    )


def _completar_perfil(usuario, datos_estudiante):
    perfil, _ = PerfilUsuario.objects.get_or_create(
        usuario=usuario, defaults={"rut": ""}
    )
    campos = (
        ("rut", datos_estudiante.get("rut")),
        ("telefono", datos_estudiante.get("telefono")),
        ("anio_ingreso", datos_estudiante.get("anio_ingreso")),
        ("nivel_estudios", datos_estudiante.get("nivel_estudios")),
    )
    cambio = False
    for campo, valor in campos:
        if valor and not getattr(perfil, campo):
            setattr(perfil, campo, valor)
            cambio = True
    if cambio:
        perfil.save()
    return perfil


@transaction.atomic
def importar_formulario(usuario, archivo):
    """Importa el Formulario de Inscripcion en Word (RF-03, RNF-07).

    Exige el permiso practicas.add_practica (el superusuario lo tiene).
    Crea o actualiza el borrador del estudiante, completa su perfil si
    esta vacio y guarda el archivo como documento tipo formulario.
    Devuelve (practica, avisos).
    """
    if not (
        usuario is not None
        and getattr(usuario, "is_authenticated", False)
        and usuario.has_perm("practicas.add_practica")
    ):
        raise ValidationError("No tiene permiso para importar el formulario.")
    if archivo is None:
        raise ValidationError("Debe adjuntar el formulario en Word.")
    _validar_docx(archivo)

    _reset_archivo(archivo)
    try:
        datos, avisos = leer_formulario(archivo)
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError(f"No se pudo leer el formulario: {exc}")
    _reset_archivo(archivo)

    datos_empresa = datos.get("empresa") or {}
    datos_supervisor = datos.get("supervisor") or {}
    datos_practica = datos.get("practica") or {}
    datos_estudiante = datos.get("estudiante") or {}

    if not datos_empresa.get("rut") or not datos_empresa.get("nombre"):
        raise ValidationError(
            "El formulario no indica los datos de la empresa (nombre y RUT)."
        )
    if not datos_supervisor.get("nombre") or not datos_supervisor.get("correo"):
        raise ValidationError(
            "El formulario no indica los datos del supervisor (nombre y correo)."
        )

    proceso = ProcesoAcademico.objects.filter(activo=True).order_by("-id").first()
    if proceso is None:
        raise ValidationError("No hay un proceso académico activo.")

    rut_empresa = datos_empresa["rut"]
    empresa, _ = Empresa.objects.get_or_create(
        rut=rut_empresa,
        defaults={
            "nombre": datos_empresa.get("nombre") or "",
            "direccion": datos_empresa.get("direccion") or "",
            "telefono": datos_empresa.get("telefono") or "",
            "actividad": datos_empresa.get("actividad") or "",
            "actividad_otra": datos_empresa.get("actividad_otra") or "",
            "trabajadores": datos_empresa.get("trabajadores") or "",
            "ventas": datos_empresa.get("ventas") or "",
            "naturaleza": datos_empresa.get("naturaleza") or "",
        },
    )
    correo_supervisor = datos_supervisor["correo"]
    supervisor, _ = Supervisor.objects.get_or_create(
        empresa=empresa,
        correo=correo_supervisor,
        defaults={
            "nombre": datos_supervisor.get("nombre") or "",
            "cargo": datos_supervisor.get("cargo") or "",
            "area": datos_supervisor.get("area") or "",
            "telefono": datos_supervisor.get("telefono") or "",
        },
    )

    _completar_perfil(usuario, datos_estudiante)

    campos = {
        "proceso": proceso,
        "empresa": empresa,
        "supervisor": supervisor,
        "como_consiguio": datos_practica.get("como_consiguio") or "",
        "como_consiguio_otro": datos_practica.get("como_consiguio_otro") or "",
        "modalidad": datos_practica.get("modalidad") or "",
        "supervision_remota": datos_practica.get("supervision_remota") or "",
        "plataforma": datos_practica.get("plataforma") or "",
        "fecha_inicio": datos_practica.get("fecha_inicio"),
        "fecha_termino": datos_practica.get("fecha_termino"),
        "total_horas": datos_practica.get("total_horas"),
        "dias_trabajo": datos_practica.get("dias_trabajo") or "",
        "horario": datos_practica.get("horario") or "",
        "colacion": datos_practica.get("colacion") or "",
    }

    practica = (
        Practica.objects.filter(estudiante=usuario, estado=Estado.BORRADOR)
        .order_by("-id")
        .first()
    )
    if practica is None:
        practica = Practica.objects.create(
            estudiante=usuario, estado=Estado.BORRADOR, **campos
        )
    else:
        for campo, valor in campos.items():
            setattr(practica, campo, valor)
        practica.save()

    _reset_archivo(archivo)
    adjuntar_documento(
        practica, Documento.Tipo.FORMULARIO, archivo, usuario
    )
    return practica, avisos


@transaction.atomic
def importar_plan(practica, archivo, usuario):
    """Importa el Plan de Practica en Word (RF-04).

    Exige estado borrador o con_observaciones. Reemplaza el plan y sus
    items, guarda fechas y horas del plan, adjunta el archivo Word y
    devuelve los avisos de leer_plan mas los de coinciden_fechas.
    """
    if _valor(practica.estado) not in (
        Estado.BORRADOR,
        Estado.CON_OBSERVACIONES,
    ):
        raise ValidationError(
            "Solo se puede importar el plan en estado borrador o con observaciones."
        )
    if archivo is None:
        raise ValidationError("Debe adjuntar el plan en Word.")
    _validar_docx(archivo)

    _reset_archivo(archivo)
    try:
        datos, avisos = leer_plan(archivo)
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError(f"No se pudo leer el plan: {exc}")
    _reset_archivo(archivo)

    datos_practica = datos.get("practica") or {}
    PlanPractica.objects.filter(practica=practica).delete()
    plan = PlanPractica.objects.create(
        practica=practica,
        objetivo_general=datos.get("objetivo_general") or "",
        software=datos.get("software") or "",
        fecha_inicio=datos_practica.get("fecha_inicio"),
        fecha_termino=datos_practica.get("fecha_termino"),
        total_horas=datos_practica.get("total_horas"),
    )
    items = []
    for objetivo in datos.get("objetivos", []):
        items.append(
            ItemPlan(
                plan=plan,
                tipo=ItemPlan.Tipo.OBJETIVO,
                codigo=objetivo.get("codigo") or "",
                texto=objetivo.get("texto") or "",
            )
        )
    for actividad in datos.get("actividades", []):
        items.append(
            ItemPlan(
                plan=plan,
                tipo=ItemPlan.Tipo.ACTIVIDAD,
                codigo=actividad.get("codigo") or "",
                texto=actividad.get("texto") or "",
            )
        )
    for producto in datos.get("productos", []):
        items.append(
            ItemPlan(
                plan=plan,
                tipo=ItemPlan.Tipo.PRODUCTO,
                codigo=producto.get("codigo") or "",
                texto=producto.get("texto") or "",
            )
        )
    ItemPlan.objects.bulk_create(items)

    formulario = {
        "practica": {
            "fecha_inicio": practica.fecha_inicio,
            "fecha_termino": practica.fecha_termino,
            "total_horas": practica.total_horas,
        }
    }
    avisos = list(avisos) + coinciden_fechas(formulario, datos)

    _reset_archivo(archivo)
    adjuntar_documento(practica, Documento.Tipo.PLAN, archivo, usuario)
    return avisos


@transaction.atomic
def enviar_postulacion(practica, usuario):
    """Envia la postulacion validando todos los requisitos (RF-05, RF-06, RF-10)."""
    if not (
        usuario is not None
        and getattr(usuario, "is_authenticated", False)
        and practica.estudiante_id == usuario.pk
    ):
        raise ValidationError("La práctica no pertenece al usuario.")
    estado = _valor(practica.estado)
    if estado not in (Estado.BORRADOR, Estado.CON_OBSERVACIONES):
        raise ValidationError(
            "Solo se puede enviar una postulación en estado borrador o con observaciones."
        )

    hoy = timezone.localdate()
    proceso = practica.proceso

    # (1) plazo de postulacion y de correccion
    if hoy > proceso.fecha_limite_postulacion:
        raise ValidationError(
            "El plazo de postulación venció el "
            f"{proceso.fecha_limite_postulacion:%d-%m-%Y}."
        )
    if estado == Estado.CON_OBSERVACIONES:
        if not practica.fecha_limite_correccion or hoy > practica.fecha_limite_correccion:
            raise ValidationError("El plazo para corregir la postulación venció.")

    # (2) anticipacion minima en dias habiles
    if not practica.fecha_inicio:
        raise ValidationError("Falta la fecha de inicio de la práctica.")
    fecha_minima = dias_habiles_despues(hoy, proceso.dias_habiles_anticipacion)
    if practica.fecha_inicio < fecha_minima:
        raise ValidationError(
            "La fecha de inicio debe ser al menos "
            f"{proceso.dias_habiles_anticipacion} días hábiles posterior a hoy."
        )

    # (3) fechas y horas
    if not practica.fecha_termino:
        raise ValidationError("Falta la fecha de término de la práctica.")
    if practica.fecha_termino <= practica.fecha_inicio:
        raise ValidationError(
            "La fecha de término debe ser posterior a la fecha de inicio."
        )
    if practica.total_horas is None or practica.total_horas < proceso.horas_minimas:
        raise ValidationError(
            f"El total de horas debe ser al menos {proceso.horas_minimas}."
        )

    # (4) plan con objetivo general, 3 objetivos, 1 actividad y 1 producto
    try:
        plan = practica.plan
    except PlanPractica.DoesNotExist:
        raise ValidationError("Falta el plan de práctica.")
    if not (plan.objetivo_general or "").strip():
        raise ValidationError("El plan debe indicar el objetivo general.")
    items = plan.items.all()
    if items.filter(tipo=ItemPlan.Tipo.OBJETIVO).count() < 3:
        raise ValidationError(
            "El plan debe tener al menos 3 objetivos específicos."
        )
    if not items.filter(tipo=ItemPlan.Tipo.ACTIVIDAD).exists():
        raise ValidationError("El plan debe tener al menos una actividad.")
    if not items.filter(tipo=ItemPlan.Tipo.PRODUCTO).exists():
        raise ValidationError("El plan debe tener al menos un producto.")

    # (5) fechas y horas coincidentes con el plan
    if (
        practica.fecha_inicio != plan.fecha_inicio
        or practica.fecha_termino != plan.fecha_termino
        or practica.total_horas != plan.total_horas
    ):
        raise ValidationError(
            "Las fechas y horas de la práctica no coinciden con las del plan."
        )

    # (6) formulario y plan firmados en PDF
    if not practica.documentos.filter(tipo=Documento.Tipo.FORMULARIO_FIRMADO).exists():
        raise ValidationError("Falta el formulario firmado en PDF.")
    if not practica.documentos.filter(tipo=Documento.Tipo.PLAN_FIRMADO).exists():
        raise ValidationError("Falta el plan firmado en PDF.")

    practica.fecha_recepcion = hoy
    practica.save(update_fields=["fecha_recepcion"])
    registrar_estado(
        practica, Estado.ENVIADA, usuario, comentario="Postulación enviada"
    )

    destinatarios = [practica.estudiante.email] + correos_con_permiso(
        "practicas.recibir_practica"
    )
    notificar(
        destinatarios,
        "Postulación de práctica enviada",
        f"La postulación de {practica.estudiante.get_full_name() or practica.estudiante.username} "
        f"para {practica.empresa} fue enviada.",
        "postulacion_enviada",
        practica,
    )
    return practica


@transaction.atomic
def recibir_practica(practica, usuario):
    """Registra la recepcion de una postulacion enviada (RF-08)."""
    if _valor(practica.estado) != Estado.ENVIADA:
        raise ValidationError(
            "Solo se puede recibir una postulación en estado enviada."
        )
    hoy = timezone.localdate()
    practica.fecha_limite_revision = dias_habiles_despues(hoy, 5)
    practica.save(update_fields=["fecha_limite_revision"])
    registrar_estado(
        practica, Estado.EN_REVISION, usuario, comentario="Recepción registrada"
    )
    notificar(
        [practica.estudiante.email],
        "Postulación recibida",
        "La secretaría recibió su postulación. "
        f"La revisión tiene plazo hasta el {practica.fecha_limite_revision:%d-%m-%Y}.",
        "postulacion_recibida",
        practica,
    )
    return practica


@transaction.atomic
def resolver_practica(practica, decision, comentario, usuario):
    """Aprueba, observa o rechaza una postulacion en revision (RF-09, RF-10)."""
    decision_val = _valor(decision)
    if decision_val not in (
        Estado.APROBADA,
        Estado.CON_OBSERVACIONES,
        Estado.RECHAZADA,
    ):
        raise ValidationError(
            "La decisión debe ser aprobada, con observaciones o rechazada."
        )
    if _valor(practica.estado) != Estado.EN_REVISION:
        raise ValidationError(
            "Solo se puede resolver una postulación en estado en revisión."
        )
    comentario = (comentario or "").strip()
    if decision_val == Estado.CON_OBSERVACIONES and not comentario:
        raise ValidationError(
            "Debe indicar un comentario con las observaciones."
        )

    if decision_val == Estado.CON_OBSERVACIONES:
        practica.fecha_limite_correccion = dias_habiles_despues(
            timezone.localdate(), 10
        )
        practica.save(update_fields=["fecha_limite_correccion"])

    registrar_estado(practica, decision_val, usuario, comentario=comentario)

    asuntos = {
        Estado.APROBADA: "Postulación aprobada",
        Estado.CON_OBSERVACIONES: "Postulación con observaciones",
        Estado.RECHAZADA: "Postulación rechazada",
    }
    cuerpo = f"Su postulación fue {decision_val.replace('_', ' ')}."
    if comentario:
        cuerpo += f"\nComentario: {comentario}"
    if decision_val == Estado.CON_OBSERVACIONES:
        cuerpo += (
            "\nPlazo de corrección hasta el "
            f"{practica.fecha_limite_correccion:%d-%m-%Y}."
        )
    notificar(
        [practica.estudiante.email],
        asuntos[decision_val],
        cuerpo,
        f"postulacion_{decision_val}",
        practica,
    )
    return practica


@transaction.atomic
def enviar_carta(practica, archivo, usuario):
    """Adjunta la Carta de Aceptacion y Compromiso (RF-11)."""
    if _valor(practica.estado) != Estado.APROBADA:
        raise ValidationError(
            "Solo se puede enviar la carta a una postulación aprobada."
        )
    documento = adjuntar_documento(
        practica, Documento.Tipo.CARTA, archivo, usuario
    )
    notificar(
        [practica.estudiante.email],
        "Carta de aceptación y compromiso disponible",
        "La secretaría adjuntó la Carta de Aceptación y Compromiso. "
        "Puede descargarla desde la plataforma.",
        "carta_enviada",
        practica,
    )
    return documento


@transaction.atomic
def subir_carta_firmada(practica, archivo, usuario):
    """Sube la carta firmada por la empresa (RF-12)."""
    if _valor(practica.estado) != Estado.APROBADA:
        raise ValidationError(
            "Solo se puede subir la carta firmada a una postulación aprobada."
        )
    if not practica.documentos.filter(tipo=Documento.Tipo.CARTA).exists():
        raise ValidationError(
            "Todavía no existe la carta de aceptación para firmar."
        )
    return adjuntar_documento(
        practica, Documento.Tipo.CARTA_FIRMADA, archivo, usuario
    )


@transaction.atomic
def autorizar_inicio(practica, usuario):
    """Autoriza el inicio de la practica (RF-12)."""
    if _valor(practica.estado) != Estado.APROBADA:
        raise ValidationError(
            "Solo se puede autorizar el inicio de una práctica aprobada."
        )
    fecha_inicio = practica.fecha_inicio
    if not fecha_inicio:
        raise ValidationError("Falta la fecha de inicio de la práctica.")
    hoy = timezone.localdate()
    if hoy > fecha_inicio:
        raise ValidationError(
            "La fecha de inicio ya pasó; no se puede autorizar el inicio."
        )
    cartas_firmadas = practica.documentos.filter(
        tipo=Documento.Tipo.CARTA_FIRMADA
    )
    carta_valida = False
    for documento in cartas_firmadas:
        fecha = documento.fecha
        if timezone.is_aware(fecha):
            fecha = timezone.localtime(fecha)
        if fecha.date() <= fecha_inicio:
            carta_valida = True
            break
    if not carta_valida:
        raise ValidationError(
            "Falta la carta firmada recibida en o antes de la fecha de inicio."
        )

    registrar_estado(
        practica, Estado.AUTORIZADA, usuario, comentario="Inicio autorizado"
    )
    notificar(
        [practica.estudiante.email],
        "Inicio de práctica autorizado",
        f"Su práctica fue autorizada para comenzar el {fecha_inicio:%d-%m-%Y}.",
        "inicio_autorizado",
        practica,
    )
    return practica


@transaction.atomic
def guardar_bitacora(practica, datos, usuario):
    """Crea o actualiza la bitacora semanal (RF-13)."""
    estado = _valor(practica.estado)
    if estado not in (Estado.AUTORIZADA, Estado.EN_DESARROLLO):
        raise ValidationError(
            "La bitácora solo se puede registrar con la práctica autorizada o en desarrollo."
        )
    hoy = timezone.localdate()
    if not practica.fecha_inicio or practica.fecha_inicio > hoy:
        raise ValidationError(
            "La práctica aún no comienza; no se puede registrar la bitácora."
        )
    try:
        semana = int(datos.get("semana"))
    except (TypeError, ValueError):
        raise ValidationError("El número de semana debe ser mayor que 0.")
    if semana <= 0:
        raise ValidationError("El número de semana debe ser mayor que 0.")
    try:
        horas = int(datos.get("horas"))
    except (TypeError, ValueError):
        raise ValidationError("Las horas deben ser un número entre 1 y 60.")
    if horas < 1 or horas > 60:
        raise ValidationError("Las horas deben estar entre 1 y 60.")
    fecha_inicio_semana = datos.get("fecha_inicio_semana")
    if not fecha_inicio_semana:
        raise ValidationError("Falta la fecha de inicio de la semana.")

    if estado == Estado.AUTORIZADA:
        registrar_estado(
            practica,
            Estado.EN_DESARROLLO,
            usuario,
            comentario="Inicio del desarrollo con la primera bitácora",
        )

    bitacora, _ = BitacoraSemana.objects.update_or_create(
        practica=practica,
        semana=semana,
        defaults={
            "fecha_inicio_semana": fecha_inicio_semana,
            "horas": horas,
            "actividades": datos.get("actividades") or "",
            "herramientas": datos.get("herramientas") or "",
            "dificultades": datos.get("dificultades") or "",
            "soluciones": datos.get("soluciones") or "",
            "resultados": datos.get("resultados") or "",
        },
    )
    return bitacora


@transaction.atomic
def notificar_termino(practica, usuario):
    """Notifica el termino de la practica (RF-14)."""
    if _valor(practica.estado) != Estado.EN_DESARROLLO:
        raise ValidationError(
            "Solo se puede notificar el término de una práctica en desarrollo."
        )
    fecha_termino = practica.fecha_termino
    if not fecha_termino:
        raise ValidationError("Falta la fecha de término de la práctica.")
    hoy = timezone.localdate()
    if hoy < fecha_termino:
        raise ValidationError(
            f"Aún no se cumple la fecha de término ({fecha_termino:%d-%m-%Y})."
        )
    total_horas = (
        practica.bitacoras.aggregate(total=Sum("horas"))["total"] or 0
    )
    minimo = practica.proceso.horas_minimas
    if total_horas < minimo:
        raise ValidationError(
            f"Las horas registradas en la bitácora ({total_horas}) no alcanzan "
            f"el mínimo de {minimo} horas."
        )

    comentario = ""
    if hoy > fecha_termino + timedelta(days=10):
        comentario = "Notificado fuera de plazo"

    practica.fecha_aviso_termino = hoy
    practica.save(update_fields=["fecha_aviso_termino"])
    registrar_estado(
        practica,
        Estado.TERMINO_NOTIFICADO,
        usuario,
        comentario=comentario,
    )

    destinatarios = [practica.estudiante.email] + correos_con_permiso(
        "practicas.gestionar_cierre"
    )
    cuerpo = (
        f"El estudiante notificó el término de su práctica el {hoy:%d-%m-%Y}."
    )
    if comentario:
        cuerpo += f" ({comentario})"
    notificar(
        destinatarios,
        "Término de práctica notificado",
        cuerpo,
        "termino_notificado",
        practica,
    )
    return practica


@transaction.atomic
def enviar_constancia(practica, archivo, usuario):
    """Adjunta la constancia de termino (RF-15)."""
    if _valor(practica.estado) != Estado.TERMINO_NOTIFICADO:
        raise ValidationError(
            "Solo se puede enviar la constancia con el término notificado."
        )
    documento = adjuntar_documento(
        practica, Documento.Tipo.CONSTANCIA, archivo, usuario
    )
    notificar(
        [practica.estudiante.email],
        "Constancia de término disponible",
        "La secretaría adjuntó la constancia de término. "
        "Debe descargarla, firmarla y subirla nuevamente.",
        "constancia_enviada",
        practica,
    )
    return documento


def registrar_encuesta(practica, usuario=None):
    """Marca la encuesta de percepcion como respondida (RF-15)."""
    practica.encuesta_respondida = True
    practica.save(update_fields=["encuesta_respondida"])
    return practica


@transaction.atomic
def entregar_informe(practica, archivo, usuario, anexos=None):
    """Entrega el informe (primera entrega o correccion) (RF-18, RF-23)."""
    from apps.evaluaciones.models import (
        EvaluacionInforme,
        IndicadorRubrica,
        PuntajeIndicador,
    )

    estado = _valor(practica.estado)
    if estado not in (Estado.TERMINO_NOTIFICADO, Estado.INFORME_PENDIENTE):
        raise ValidationError(
            "El informe solo se puede entregar con el término notificado "
            "o cuando está pendiente de corrección."
        )
    hoy = timezone.localdate()

    if estado == Estado.TERMINO_NOTIFICADO:
        fecha_termino = practica.fecha_termino
        if not fecha_termino:
            raise ValidationError("Falta la fecha de término de la práctica.")
        if hoy > fecha_termino + timedelta(days=30):
            raise ValidationError(
                "El plazo de 30 días corridos para entregar el informe venció."
            )
        documento = adjuntar_documento(
            practica, Documento.Tipo.INFORME, archivo, usuario
        )
        if anexos:
            adjuntar_documento(
                practica, Documento.Tipo.ANEXOS, anexos, usuario
            )
        practica.fecha_entrega_informe = hoy
        practica.save(update_fields=["fecha_entrega_informe"])
        registrar_estado(
            practica,
            Estado.INFORME_RECIBIDO,
            usuario,
            comentario="Informe entregado",
        )
        return documento

    # Correccion de informe pendiente
    if (
        not practica.fecha_limite_correccion
        or hoy > practica.fecha_limite_correccion
    ):
        raise ValidationError(
            "El plazo para corregir el informe venció."
        )
    anterior = (
        practica.evaluaciones_informe.order_by("-numero", "-id").first()
    )
    if anterior is None:
        raise ValidationError(
            "No existe una evaluación previa para corregir el informe."
        )

    documento = adjuntar_documento(
        practica, Documento.Tipo.INFORME, archivo, usuario
    )
    if anexos:
        adjuntar_documento(practica, Documento.Tipo.ANEXOS, anexos, usuario)

    nueva = EvaluacionInforme.objects.create(
        practica=practica,
        rubrica=anterior.rubrica,
        docente=anterior.docente,
        numero=anterior.numero + 1,
        estado=EvaluacionInforme.Estado.BORRADOR,
    )
    indicadores = IndicadorRubrica.objects.filter(
        seccion__rubrica=anterior.rubrica
    )
    PuntajeIndicador.objects.bulk_create(
        [
            PuntajeIndicador(evaluacion=nueva, indicador=indicador)
            for indicador in indicadores
        ]
    )

    registrar_estado(
        practica,
        Estado.EN_EVALUACION,
        usuario,
        comentario="Informe corregido entregado",
    )
    notificar(
        [anterior.docente.email],
        "Informe corregido para evaluación",
        f"El estudiante entregó la corrección del informe de práctica "
        f"(evaluación número {nueva.numero}).",
        "informe_corregido",
        practica,
    )
    return documento


@transaction.atomic
def formalizar_recepcion(practica, usuario):
    """Formaliza la recepcion del informe (RF-19)."""
    if _valor(practica.estado) != Estado.INFORME_RECIBIDO:
        raise ValidationError(
            "Solo se puede formalizar la recepción de un informe recibido."
        )
    hoy = timezone.localdate()
    if hoy >= practica.proceso.encuesta_desde and not practica.encuesta_respondida:
        raise ValidationError(
            "La encuesta de percepción es obligatoria para formalizar el informe."
        )
    practica.recepcion_formalizada = True
    practica.save(update_fields=["recepcion_formalizada"])
    revisar_habilitacion(practica)
    return practica


def revisar_habilitacion(practica):
    """Revisa la evaluacion del supervisor y habilita o reprueba (RF-19).

    Si la recepcion esta formalizada y el supervisor ya respondio:
    - nota menor que proceso.nota_minima: la practica queda reprobada
      (correos al estudiante y a jefatura).
    - nota mayor o igual: queda habilitada para evaluacion.
    Si el supervisor aun no responde, no hace nada: el informe espera.
    """
    from apps.evaluaciones.models import EvaluacionSupervisor

    if not practica.recepcion_formalizada:
        return None
    try:
        evaluacion = EvaluacionSupervisor.objects.get(practica=practica)
    except EvaluacionSupervisor.DoesNotExist:
        return None
    if evaluacion.respondida_en is None or evaluacion.nota is None:
        return None

    proceso = practica.proceso
    if evaluacion.nota < proceso.nota_minima:
        estado_actual = _valor(practica.estado)
        if (
            estado_actual != Estado.REPROBADA
            and Estado.REPROBADA in TRANSICIONES.get(estado_actual, [])
        ):
            registrar_estado(
                practica,
                Estado.REPROBADA,
                usuario=None,
                comentario=(
                    f"Evaluación del supervisor con nota {evaluacion.nota} "
                    f"inferior a la mínima {proceso.nota_minima}."
                ),
            )
            destinatarios = [
                practica.estudiante.email
            ] + correos_con_permiso("practicas.resolver_practica")
            notificar(
                destinatarios,
                "Práctica reprobada por evaluación del supervisor",
                "La evaluación del supervisor obtuvo nota "
                f"{evaluacion.nota}, inferior a la nota mínima "
                f"{proceso.nota_minima}. La práctica queda reprobada.",
                "practica_reprobada",
                practica,
            )
            return "reprobada"
        return None
    return "habilitada"


def esta_habilitada_para_evaluacion(practica):
    """Indica si la practica aparece como habilitada para evaluacion."""
    from apps.evaluaciones.models import EvaluacionSupervisor

    if _valor(practica.estado) != Estado.INFORME_RECIBIDO:
        return False
    if not practica.recepcion_formalizada:
        return False
    try:
        evaluacion = practica.evaluacion_supervisor
    except EvaluacionSupervisor.DoesNotExist:
        return False
    return (
        evaluacion.respondida_en is not None
        and evaluacion.nota is not None
        and evaluacion.nota >= practica.proceso.nota_minima
    )


@transaction.atomic
def asignar_docente(practica, docente, usuario):
    """Asigna docente evaluador y crea la evaluacion en borrador (RF-21)."""
    from apps.evaluaciones.models import (
        EvaluacionInforme,
        EvaluacionSupervisor,
        IndicadorRubrica,
        PuntajeIndicador,
        Rubrica,
    )

    if _valor(practica.estado) != Estado.INFORME_RECIBIDO:
        raise ValidationError(
            "Solo se puede asignar docente a prácticas con informe recibido."
        )
    if not practica.recepcion_formalizada:
        raise ValidationError(
            "Debe formalizar la recepción del informe antes de asignar docente."
        )
    try:
        evaluacion_supervisor = practica.evaluacion_supervisor
    except EvaluacionSupervisor.DoesNotExist:
        raise ValidationError("El supervisor aún no ha respondido su evaluación.")
    if (
        evaluacion_supervisor.respondida_en is None
        or evaluacion_supervisor.nota is None
    ):
        raise ValidationError("El supervisor aún no ha respondido su evaluación.")
    if evaluacion_supervisor.nota < practica.proceso.nota_minima:
        raise ValidationError(
            "El supervisor no aprobó la práctica (nota inferior a la mínima)."
        )

    rubrica = Rubrica.objects.filter(activa=True).order_by("-id").first()
    if rubrica is None:
        raise ValidationError("No hay una rúbrica activa.")
    if docente is None:
        raise ValidationError("Debe indicar un docente evaluador.")
    if not docente.has_perm("practicas.evaluar_informe"):
        raise ValidationError(
            "El usuario seleccionado no tiene permiso para evaluar informes."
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
    indicadores = IndicadorRubrica.objects.filter(seccion__rubrica=rubrica)
    PuntajeIndicador.objects.bulk_create(
        [
            PuntajeIndicador(evaluacion=evaluacion, indicador=indicador)
            for indicador in indicadores
        ]
    )

    registrar_estado(
        practica,
        Estado.EN_EVALUACION,
        usuario,
        comentario="Docente evaluador asignado",
    )
    notificar(
        [docente.email, practica.estudiante.email],
        "Docente asignado a la evaluación del informe",
        f"Se asignó a {docente.get_full_name() or docente.username} como docente "
        f"evaluador del informe de {practica.estudiante.get_full_name() or practica.estudiante.username}.",
        "docente_asignado",
        practica,
    )
    return evaluacion


@transaction.atomic
def procesar_plazos(hoy=None):
    """Procesa plazos vencidos y envia recordatorios (RF-27).

    (1) con_observaciones vencida -> cancelada.
    (2) informe_pendiente vencida -> reprobada.
    (3) recordatorios por correo: 2 dias o menos para corregir, 8 o mas
        dias desde el termino sin notificar, o 5 dias o menos para los
        30 dias de entrega del informe.
    Devuelve {"canceladas": n, "recordadas": n}.
    """
    hoy = hoy or timezone.localdate()
    canceladas = 0
    recordadas = 0

    # (1) correcciones de postulacion vencidas
    for practica in Practica.objects.filter(
        estado=Estado.CON_OBSERVACIONES,
        fecha_limite_correccion__isnull=False,
        fecha_limite_correccion__lt=hoy,
    ):
        registrar_estado(
            practica,
            Estado.CANCELADA,
            usuario=None,
            comentario="Plazo de corrección vencido.",
        )
        canceladas += 1

    # (2) correcciones de informe vencidas
    for practica in Practica.objects.filter(
        estado=Estado.INFORME_PENDIENTE,
        fecha_limite_correccion__isnull=False,
        fecha_limite_correccion__lt=hoy,
    ):
        registrar_estado(
            practica,
            Estado.REPROBADA,
            usuario=None,
            comentario="Plazo de corrección del informe vencido.",
        )

    # (3a) faltan 2 dias o menos para el plazo de una correccion
    limite_correccion = hoy + timedelta(days=2)
    for practica in Practica.objects.filter(
        estado__in=[Estado.CON_OBSERVACIONES, Estado.INFORME_PENDIENTE],
        fecha_limite_correccion__gte=hoy,
        fecha_limite_correccion__lte=limite_correccion,
    ):
        creadas = notificar(
            [practica.estudiante.email],
            "Recordatorio: plazo de corrección próximo a vencer",
            "Su plazo de corrección vence el "
            f"{practica.fecha_limite_correccion:%d-%m-%Y}.",
            "recordatorio_correccion",
            practica,
        )
        if creadas:
            recordadas += 1

    # (3b) 8 o mas dias corridos desde el termino sin notificar
    limite_termino = hoy - timedelta(days=8)
    for practica in Practica.objects.filter(
        estado=Estado.EN_DESARROLLO,
        fecha_termino__isnull=False,
        fecha_termino__lte=limite_termino,
    ):
        creadas = notificar(
            [practica.estudiante.email],
            "Recordatorio: notifique el término de su práctica",
            "Han pasado 8 o más días desde la fecha de término "
            f"({practica.fecha_termino:%d-%m-%Y}) y aún no notifica el término.",
            "recordatorio_termino",
            practica,
        )
        if creadas:
            recordadas += 1

    # (3c) faltan 5 dias o menos para los 30 dias de entrega del informe
    desde_termino = hoy - timedelta(days=30)
    hasta_termino = hoy - timedelta(days=25)
    for practica in Practica.objects.filter(
        estado=Estado.TERMINO_NOTIFICADO,
        fecha_termino__isnull=False,
        fecha_termino__gte=desde_termino,
        fecha_termino__lte=hasta_termino,
    ):
        creadas = notificar(
            [practica.estudiante.email],
            "Recordatorio: queda poco para entregar el informe",
            "Recuerde que el informe debe entregarse dentro de los 30 días "
            f"corridos desde el término ({practica.fecha_termino:%d-%m-%Y}).",
            "recordatorio_informe",
            practica,
        )
        if creadas:
            recordadas += 1

    return {"canceladas": canceladas, "recordadas": recordadas}


@transaction.atomic
def registrar_banner(practica, usuario):
    """Registra la practica finalizada en Banner (RF-24)."""
    if _valor(practica.estado) != Estado.FINALIZADA:
        raise ValidationError(
            "Solo se puede registrar en Banner una práctica finalizada."
        )
    practica.registrada_en_banner = True
    practica.save(update_fields=["registrada_en_banner"])
    return practica


def resumen_por_etapa():
    """Cantidad de practicas por etapa y estado (RF-25).

    Devuelve un diccionario {etapa: {estado: cantidad}} con las etapas
    y estados que tienen practicas. NOMBRES_ETAPA entrega el nombre de
    cada etapa.
    """
    resumen = {}
    filas = (
        Practica.objects.values("estado")
        .annotate(total=Count("id"))
        .order_by("estado")
    )
    for fila in filas:
        estado = fila["estado"]
        etapa = ETAPA_DE_ESTADO.get(estado, 0)
        resumen.setdefault(etapa, {})[estado] = fila["total"]
    return resumen


def plazos_por_vencer(dias=3):
    """Practicas con una fecha limite dentro de los proximos dias (RF-25)."""
    hoy = timezone.localdate()
    limite = hoy + timedelta(days=dias)
    return (
        Practica.objects.filter(
            Q(fecha_limite_correccion__gte=hoy, fecha_limite_correccion__lte=limite)
            | Q(fecha_limite_revision__gte=hoy, fecha_limite_revision__lte=limite)
        )
        .select_related("estudiante", "empresa")
        .distinct()
    )


def carga_docentes():
    """Evaluaciones en borrador por docente (RF-25).

    Devuelve una lista de diccionarios con las claves:
    docente_id, docente__username, docente__first_name,
    docente__last_name y total.
    """
    from apps.evaluaciones.models import EvaluacionInforme

    filas = (
        EvaluacionInforme.objects.filter(
            estado=EvaluacionInforme.Estado.BORRADOR
        )
        .values(
            "docente_id",
            "docente__username",
            "docente__first_name",
            "docente__last_name",
        )
        .annotate(total=Count("id"))
        .order_by("-total", "docente__username")
    )
    return list(filas)


def promedio_notas():
    """Promedio de nota_final de las practicas finalizadas (RF-25).

    Devuelve Decimal con un decimal o None si no hay finalizadas.
    """
    promedio = Practica.objects.filter(
        estado=Estado.FINALIZADA, nota_final__isnull=False
    ).aggregate(promedio=Avg("nota_final"))["promedio"]
    if promedio is None:
        return None
    return Decimal(str(promedio)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)

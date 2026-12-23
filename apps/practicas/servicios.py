"""Servicios de flujo de Practicas IICG.

Toda funcion que toca varias tablas usa transaction.atomic().
Si una regla no se cumple, lanza ValidationError con mensaje en espanol.
"""

from datetime import timedelta
from django.db import transaction, models
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.practicas.models import (
    Practica,
    Documento,
    PlanPractica,
    ItemPlan,
    BitacoraSemana,
    HistorialEtapa,
    ProcesoAcademico,
)
from apps.organizaciones.models import Empresa, Supervisor
from apps.cuentas.models import PerfilUsuario
from apps.evaluaciones.models import (
    EvaluacionInforme,
    PuntajeIndicador,
    Rubrica,
    EvaluacionSupervisor,
)
from apps.practicas.lectores import leer_formulario, leer_plan, coinciden_fechas
from apps.notificaciones.servicios import notificar, correos_con_permiso

# ---------------------------------------------------------------------------
# Etapas y transiciones
# ---------------------------------------------------------------------------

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

ETAPA_NOMBRE = {
    1: "Preparación",
    2: "Documentación",
    3: "Revisión",
    4: "Desarrollo",
    5: "Término",
    6: "Informe",
    7: "Cierre",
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
}


def _destinatarios_unicos(*listas):
    visto = set()
    resultado = []
    for lista in listas:
        for correo in lista:
            if correo and correo not in visto:
                visto.add(correo)
                resultado.append(correo)
    return resultado


# ---------------------------------------------------------------------------
# Utilidades de fecha
# ---------------------------------------------------------------------------

def dias_habiles_despues(fecha, n):
    """Devuelve fecha + n dias habiles (lunes a viernes)."""
    actual = fecha
    sumados = 0
    while sumados < n:
        actual += timedelta(days=1)
        if actual.weekday() < 5:
            sumados += 1
    return actual


# ---------------------------------------------------------------------------
# Documentos
# ---------------------------------------------------------------------------

def adjuntar_documento(practica, tipo, archivo, usuario):
    """RNF-01: valida tipo y tamaño (maximo 10 MB) y crea Documento.

    formulario y plan: solo .docx.
    anexos: .pdf o .zip.
    demas tipos: solo PDF (extension .pdf y empieza con %PDF-).
    version = cantidad de documentos del mismo tipo + 1.
    """
    try:
        archivo.seek(0)
    except Exception:
        pass
    MAX_SIZE = 10 * 1024 * 1024
    nombre = getattr(archivo, "name", "") or ""
    extension = nombre.rsplit(".", 1)[-1].lower() if "." in nombre else ""
    tipos_validos = dict(Documento.Tipo.choices)
    if tipo not in tipos_validos:
        raise ValidationError(f"Tipo de documento no valido: {tipo}.")
    if getattr(archivo, "size", None) is not None and archivo.size > MAX_SIZE:
        raise ValidationError("El archivo excede los 10 MB permitidos.")
    if tipo in ("formulario", "plan"):
        if extension != "docx":
            raise ValidationError(f"El archivo de {tipo} debe ser .docx.")
    elif tipo == "anexos":
        if extension not in ("pdf", "zip"):
            raise ValidationError("Los anexos deben ser .pdf o .zip.")
    else:
        if extension != "pdf":
            raise ValidationError("El archivo debe ser .pdf.")
        inicio = archivo.read(5)
        archivo.seek(0)
        if inicio != b"%PDF-":
            raise ValidationError("El archivo no es un PDF valido (debe empezar con %PDF-).")
    version = Documento.objects.filter(practica=practica, tipo=tipo).count() + 1
    return Documento.objects.create(
        practica=practica, tipo=tipo, archivo=archivo, version=version, subido_por=usuario
    )


# ---------------------------------------------------------------------------
# Estado e historial
# ---------------------------------------------------------------------------

@transaction.atomic
def registrar_estado(practica, nuevo_estado, usuario=None, comentario=""):
    """RNF-03: valida TRANSICIONES, cambia el estado y crea HistorialEtapa."""
    actual = practica.estado
    permitidos = TRANSICIONES.get(actual, [])
    if nuevo_estado not in permitidos:
        lista = ", ".join(permitidos) if permitidos else "ninguna"
        raise ValidationError(
            f"No se puede pasar de '{actual}' a '{nuevo_estado}'. "
            f"Transiciones permitidas desde '{actual}': {lista}."
        )
    practica.estado = nuevo_estado
    practica.save()
    HistorialEtapa.objects.create(
        practica=practica, estado=nuevo_estado, comentario=comentario, usuario=usuario
    )
    return practica


# ---------------------------------------------------------------------------
# Importacion de formulario y plan
# ---------------------------------------------------------------------------

@transaction.atomic
def importar_formulario(usuario, archivo):
    """RF-03, RNF-07: importa el formulario Word y crea/actualiza la practica en borrador.

    Exige practicas.add_practica. Devuelve (practica, avisos).
    """
    if not usuario.has_perm("practicas.add_practica"):
        raise ValidationError("No tiene permiso para importar formularios de practica.")
    datos, avisos = leer_formulario(archivo)
    est, emp, sup, pra = (
        datos["estudiante"],
        datos["empresa"],
        datos["supervisor"],
        datos["practica"],
    )
    if not emp.get("rut") or not emp.get("nombre"):
        raise ValidationError("Faltan datos de la empresa (RUT y nombre).")
    if not sup.get("correo") or not sup.get("nombre"):
        raise ValidationError("Faltan datos del supervisor (nombre y correo).")
    empresa, _creada = Empresa.objects.get_or_create(
        rut=emp["rut"],
        defaults={
            "nombre": emp.get("nombre") or "",
            "direccion": emp.get("direccion") or "",
            "actividad": emp.get("actividad") or "otra",
            "actividad_otra": emp.get("actividad_otra") or "",
            "trabajadores": emp.get("trabajadores") or "micro",
            "ventas": emp.get("ventas") or "micro",
            "naturaleza": emp.get("naturaleza") or "privada",
        },
    )
    supervisor, _creada = Supervisor.objects.get_or_create(
        empresa=empresa,
        correo=sup["correo"],
        defaults={
            "nombre": sup.get("nombre") or "",
            "cargo": sup.get("cargo") or "",
            "area": sup.get("area") or "",
        },
    )
    proceso = ProcesoAcademico.objects.filter(activo=True).first()
    if not proceso:
        raise ValidationError("No hay un proceso academico activo.")
    practica = Practica.objects.filter(estudiante=usuario, estado="borrador").first()
    if practica is None:
        practica = Practica.objects.create(
            estudiante=usuario,
            proceso=proceso,
            empresa=empresa,
            supervisor=supervisor,
            como_consiguio=pra.get("como_consiguio") or "directa",
            como_consiguio_otro=pra.get("como_consiguio_otro") or "",
            modalidad=pra.get("modalidad") or "presencial",
            supervision_remota=pra.get("supervision_remota") or "",
            plataforma=pra.get("plataforma") or "",
            fecha_inicio=pra.get("fecha_inicio"),
            fecha_termino=pra.get("fecha_termino"),
            total_horas=pra.get("total_horas"),
            dias_trabajo=pra.get("dias_trabajo") or "",
            horario=pra.get("horario") or "",
            colacion=pra.get("colacion") or "",
            estado="borrador",
        )
    else:
        practica.empresa = empresa
        practica.supervisor = supervisor
        practica.proceso = proceso
        if pra.get("como_consiguio"):
            practica.como_consiguio = pra["como_consiguio"]
        practica.como_consiguio_otro = pra.get("como_consiguio_otro") or ""
        if pra.get("modalidad"):
            practica.modalidad = pra["modalidad"]
        practica.supervision_remota = pra.get("supervision_remota") or ""
        practica.plataforma = pra.get("plataforma") or ""
        if pra.get("fecha_inicio"):
            practica.fecha_inicio = pra["fecha_inicio"]
        if pra.get("fecha_termino"):
            practica.fecha_termino = pra["fecha_termino"]
        if pra.get("total_horas"):
            practica.total_horas = pra["total_horas"]
        practica.dias_trabajo = pra.get("dias_trabajo") or ""
        practica.horario = pra.get("horario") or ""
        practica.colacion = pra.get("colacion") or ""
        practica.estado = "borrador"
        practica.save()
    # Completa el PerfilUsuario si esta vacio.
    perfil, _creado = PerfilUsuario.objects.get_or_create(usuario=usuario)
    if not perfil.rut and est.get("rut"):
        perfil.rut = est["rut"]
    if not perfil.telefono and est.get("telefono"):
        perfil.telefono = est["telefono"]
    if perfil.anio_ingreso is None and est.get("anio_ingreso"):
        perfil.anio_ingreso = est["anio_ingreso"]
    if not perfil.nivel_estudios and est.get("nivel_estudios"):
        perfil.nivel_estudios = est["nivel_estudios"]
    perfil.save()
    if archivo:
        archivo.seek(0)
        adjuntar_documento(practica, "formulario", archivo, usuario)
    return practica, avisos


@transaction.atomic
def importar_plan(practica, archivo, usuario):
    """RF-04: importa el plan Word, reemplaza PlanPractica e ItemPlan.

    Exige estado borrador o con_observaciones. Devuelve avisos.
    """
    if practica.estado not in ("borrador", "con_observaciones"):
        raise ValidationError("Solo se puede importar el plan en borrador o con observaciones.")
    datos, avisos = leer_plan(archivo)
    pra = datos["practica"]
    plan, _creado = PlanPractica.objects.update_or_create(
        practica=practica,
        defaults={
            "objetivo_general": datos.get("objetivo_general") or "",
            "software": datos.get("software") or "",
            "fecha_inicio": pra.get("fecha_inicio"),
            "fecha_termino": pra.get("fecha_termino"),
            "total_horas": pra.get("total_horas"),
        },
    )
    ItemPlan.objects.filter(plan=plan).delete()
    items = []
    for o in datos.get("objetivos", []):
        items.append(ItemPlan(plan=plan, tipo="objetivo", codigo=o["codigo"], texto=o["texto"]))
    for a in datos.get("actividades", []):
        items.append(ItemPlan(plan=plan, tipo="actividad", codigo=a["codigo"], texto=a["texto"]))
    for p in datos.get("productos", []):
        items.append(ItemPlan(plan=plan, tipo="producto", codigo=p["codigo"], texto=p["texto"]))
    if items:
        ItemPlan.objects.bulk_create(items)
    if pra.get("fecha_inicio"):
        practica.fecha_inicio = pra["fecha_inicio"]
    if pra.get("fecha_termino"):
        practica.fecha_termino = pra["fecha_termino"]
    if pra.get("total_horas"):
        practica.total_horas = pra["total_horas"]
    practica.save()
    if archivo:
        archivo.seek(0)
        adjuntar_documento(practica, "plan", archivo, usuario)
    plan_actual = {
        "fecha_inicio": practica.fecha_inicio,
        "fecha_termino": practica.fecha_termino,
        "total_horas": practica.total_horas,
    }
    avisos = list(avisos) + coinciden_fechas(datos, {"practica": plan_actual})
    return avisos


# ---------------------------------------------------------------------------
# Postulacion
# ---------------------------------------------------------------------------

@transaction.atomic
def enviar_postulacion(practica, usuario):
    """RF-05, RF-06, RF-10: envia la postulacion si cumple todos los requisitos."""
    if practica.estado not in ("borrador", "con_observaciones"):
        raise ValidationError("Solo se puede postular desde borrador o con observaciones.")
    if practica.estudiante_id != usuario.id:
        raise ValidationError("La practica no pertenece al usuario autenticado.")
    hoy = timezone.localdate()
    proceso = practica.proceso
    if hoy > proceso.fecha_limite_postulacion:
        raise ValidationError("Se paso la fecha limite de postulacion del proceso.")
    if practica.estado == "con_observaciones":
        if not practica.fecha_limite_correccion or hoy > practica.fecha_limite_correccion:
            raise ValidationError("Se paso el plazo de correccion para reenviar.")
    if not practica.fecha_inicio:
        raise ValidationError("Falta la fecha de inicio.")
    min_inicio = dias_habiles_despues(hoy, proceso.dias_habiles_anticipacion)
    if practica.fecha_inicio < min_inicio:
        raise ValidationError(
            f"La fecha de inicio debe ser al menos {min_inicio:%d/%m/%y} "
            f"({proceso.dias_habiles_anticipacion} dias habiles desde hoy)."
        )
    if not practica.fecha_termino:
        raise ValidationError("Falta la fecha de termino.")
    if practica.fecha_termino <= practica.fecha_inicio:
        raise ValidationError("La fecha de termino debe ser posterior a la de inicio.")
    if practica.total_horas is None or practica.total_horas < proceso.horas_minimas:
        raise ValidationError(
            f"El total de horas debe ser al menos {proceso.horas_minimas}."
        )
    plan = getattr(practica, "plan", None)
    if plan is None:
        raise ValidationError("Falta el plan de practica.")
    if not plan.objetivo_general:
        raise ValidationError("El plan debe tener un objetivo general.")
    objetivos = plan.items.filter(tipo="objetivo").count()
    actividades = plan.items.filter(tipo="actividad").count()
    productos = plan.items.filter(tipo="producto").count()
    if objetivos < 3:
        raise ValidationError(
            f"El plan debe tener al menos 3 objetivos especificos (hay {objetivos})."
        )
    if actividades < 1:
        raise ValidationError("El plan debe tener al menos 1 actividad.")
    if productos < 1:
        raise ValidationError("El plan debe tener al menos 1 producto.")
    if (
        plan.fecha_inicio != practica.fecha_inicio
        or plan.fecha_termino != practica.fecha_termino
        or plan.total_horas != practica.total_horas
    ):
        raise ValidationError("Las fechas y horas de la practica deben coincidir con las del plan.")
    tipos = set(practica.documentos.values_list("tipo", flat=True))
    if "formulario_firmado" not in tipos:
        raise ValidationError("Falta el formulario firmado (PDF).")
    if "plan_firmado" not in tipos:
        raise ValidationError("Falta el plan firmado (PDF).")
    practica.fecha_recepcion = hoy
    registrar_estado(practica, "enviada", usuario=usuario, comentario="Postulacion enviada.")
    destinatarios = _destinatarios_unicos(
        [practica.estudiante.email], correos_con_permiso("practicas.recibir_practica")
    )
    notificar(
        destinatarios,
        f"Postulacion enviada: {practica}",
        f"La practica de {practica.estudiante.get_full_name() or practica.estudiante.username} "
        f"ha sido enviada a revision.",
        "postulacion_enviada",
        practica=practica,
    )
    return practica


# ---------------------------------------------------------------------------
# Recepcion y resolucion de la postulacion
# ---------------------------------------------------------------------------

@transaction.atomic
def recibir_practica(practica, usuario):
    """RF-08: enviada -> en_revision; fecha_limite_revision = hoy + 5 habiles."""
    if practica.estado != "enviada":
        raise ValidationError("Solo se puede recibir una practica enviada.")
    hoy = timezone.localdate()
    practica.fecha_limite_revision = dias_habiles_despues(hoy, 5)
    registrar_estado(practica, "en_revision", usuario=usuario, comentario="Recepcion de postulacion.")
    notificar(
        [practica.estudiante.email],
        f"Postulacion recibida: {practica}",
        f"Su practica ha sido recibida y esta en revision. "
        f"Fecha limite de revision: {practica.fecha_limite_revision:%d/%m/%y}.",
        "practica_recibida",
        practica=practica,
    )
    return practica


@transaction.atomic
def resolver_practica(practica, decision, comentario, usuario):
    """RF-09, RF-10: aprueba, observa o rechaza la practica en revision."""
    if practica.estado != "en_revision":
        raise ValidationError("Solo se puede resolver una practica en revision.")
    if decision not in ("aprobada", "con_observaciones", "rechazada"):
        raise ValidationError("Decision no valida.")
    hoy = timezone.localdate()
    if decision == "con_observaciones":
        if not comentario or not comentario.strip():
            raise ValidationError("Las observaciones requieren un comentario.")
        practica.fecha_limite_correccion = dias_habiles_despues(hoy, 10)
    registrar_estado(practica, decision, usuario=usuario, comentario=comentario or "")
    titulos = {
        "aprobada": "Practica aprobada",
        "con_observaciones": "Practica con observaciones",
        "rechazada": "Practica rechazada",
    }
    cuerpo = (
        f"Resultado de la revision: {titulos[decision].lower()}.\n"
        f"Comentario: {comentario or '-'}\n"
    )
    if decision == "con_observaciones":
        cuerpo += f"Fecha limite de correccion: {practica.fecha_limite_correccion:%d/%m/%y}."
    notificar(
        [practica.estudiante.email],
        f"{titulos[decision]}: {practica}",
        cuerpo,
        "practica_resuelta",
        practica=practica,
    )
    return practica


# ---------------------------------------------------------------------------
# Carta
# ---------------------------------------------------------------------------

@transaction.atomic
def enviar_carta(practica, archivo, usuario):
    """RF-11: exige aprobada, adjunta tipo carta y avisa al estudiante."""
    if practica.estado != "aprobada":
        raise ValidationError("Solo se puede enviar la carta desde la practica aprobada.")
    adjuntar_documento(practica, "carta", archivo, usuario)
    notificar(
        [practica.estudiante.email],
        f"Carta de aceptacion: {practica}",
        "Se ha enviado la carta de aceptacion y compromiso de su practica.",
        "carta_enviada",
        practica=practica,
    )
    return practica


@transaction.atomic
def subir_carta_firmada(practica, archivo, usuario):
    """RF-12: exige aprobada y carta previa, adjunta carta firmada."""
    if practica.estado != "aprobada":
        raise ValidationError("Solo se puede subir la carta firmada desde la practica aprobada.")
    if not practica.documentos.filter(tipo="carta").exists():
        raise ValidationError("Primero debe enviarse la carta de aceptacion.")
    adjuntar_documento(practica, "carta_firmada", archivo, usuario)
    return practica


@transaction.atomic
def autorizar_inicio(practica, usuario):
    """RF-12: exige aprobada, carta_firmada con fecha <= fecha_inicio y hoy <= fecha_inicio.

    aprobada -> autorizada.
    """
    if practica.estado != "aprobada":
        raise ValidationError("Solo se puede autorizar el inicio desde la practica aprobada.")
    if not practica.fecha_inicio:
        raise ValidationError("La practica no tiene fecha de inicio.")
    hoy = timezone.localdate()
    if hoy > practica.fecha_inicio:
        raise ValidationError("No se puede autorizar el inicio: la fecha de inicio ya paso.")
    carta = practica.documentos.filter(tipo="carta_firmada").first()
    if not carta:
        raise ValidationError("Falta la carta firmada por la empresa.")
    if carta.fecha.date() > practica.fecha_inicio:
        raise ValidationError("La carta firmada tiene fecha posterior al inicio de la practica.")
    registrar_estado(practica, "autorizada", usuario=usuario, comentario="Inicio autorizado.")
    notificar(
        [practica.estudiante.email],
        f"Inicio autorizado: {practica}",
        "Su practica ha sido autorizada. Ya puede comenzar y registrar su bitacora.",
        "inicio_autorizado",
        practica=practica,
    )
    return practica


# ---------------------------------------------------------------------------
# Bitacora
# ---------------------------------------------------------------------------

@transaction.atomic
def guardar_bitacora(practica, datos, usuario):
    """RF-13: exige autorizada o en_desarrollo, fecha_inicio <= hoy, semana > 0, horas entre 1 y 60."""
    if practica.estado not in ("autorizada", "en_desarrollo"):
        raise ValidationError("Solo se puede registrar bitacora desde autorizada o en desarrollo.")
    hoy = timezone.localdate()
    if not practica.fecha_inicio or practica.fecha_inicio > hoy:
        raise ValidationError("La fecha de inicio de la practica debe ser anterior o igual a hoy.")
    try:
        semana = int(datos.get("semana", 0))
    except (TypeError, ValueError):
        raise ValidationError("La semana debe ser un numero entero.")
    if semana <= 0:
        raise ValidationError("La semana debe ser mayor que cero.")
    try:
        horas = int(datos.get("horas", 0))
    except (TypeError, ValueError):
        raise ValidationError("Las horas deben ser un numero entero.")
    if horas < 1 or horas > 60:
        raise ValidationError("Las horas deben estar entre 1 y 60.")
    if practica.estado == "autorizada":
        registrar_estado(practica, "en_desarrollo", usuario=usuario, comentario="Primera bitacora registrada.")
    BitacoraSemana.objects.update_or_create(
        practica=practica,
        semana=semana,
        defaults={
            "fecha_inicio_semana": datos.get("fecha_inicio_semana"),
            "horas": horas,
            "actividades": datos.get("actividades") or "",
            "herramientas": datos.get("herramientas") or "",
            "dificultades": datos.get("dificultades") or "",
            "soluciones": datos.get("soluciones") or "",
            "resultados": datos.get("resultados") or "",
        },
    )
    return practica


# ---------------------------------------------------------------------------
# Termino
# ---------------------------------------------------------------------------

@transaction.atomic
def notificar_termino(practica, usuario):
    """RF-14: exige en_desarrollo y hoy >= fecha_termino; suma de horas >= minima."""
    if practica.estado != "en_desarrollo":
        raise ValidationError("Solo se puede notificar el termino desde en desarrollo.")
    hoy = timezone.localdate()
    if not practica.fecha_termino or hoy < practica.fecha_termino:
        raise ValidationError("La fecha de termino aun no ha llegado.")
    total_horas = (
        practica.bitacoras.aggregate(total=models.Sum("horas"))["total"] or 0
    )
    if total_horas < practica.proceso.horas_minimas:
        raise ValidationError(
            f"Las horas registradas ({total_horas}) son menores que el minimo "
            f"({practica.proceso.horas_minimas})."
        )
    comentario = "Termino de practica notificado."
    if hoy > practica.fecha_termino + timedelta(days=10):
        comentario = "Notificado fuera de plazo."
    practica.fecha_aviso_termino = hoy
    registrar_estado(
        practica, "termino_notificado", usuario=usuario, comentario=comentario
    )
    destinatarios = _destinatarios_unicos(
        [practica.estudiante.email], correos_con_permiso("practicas.gestionar_cierre")
    )
    notificar(
        destinatarios,
        f"Termino de practica notificado: {practica}",
        f"El estudiante ha notificado el termino de su practica el {hoy:%d/%m/%y}.\nComentario: {comentario}",
        "termino_notificado",
        practica=practica,
    )
    return practica


# ---------------------------------------------------------------------------
# Constancia y encuesta
# ---------------------------------------------------------------------------

@transaction.atomic
def enviar_constancia(practica, archivo, usuario):
    """RF-15: exige termino_notificado, adjunta tipo constancia y avisa al estudiante."""
    if practica.estado != "termino_notificado":
        raise ValidationError("Solo se puede enviar la constancia desde termino notificado.")
    adjuntar_documento(practica, "constancia", archivo, usuario)
    notificar(
        [practica.estudiante.email],
        f"Constancia de termino: {practica}",
        "Se ha enviado la constancia de termino de su practica.",
        "constancia_enviada",
        practica=practica,
    )
    return practica


def registrar_encuesta(practica, usuario):
    """RF-15: marca la encuesta de percepcion como respondida."""
    practica.encuesta_respondida = True
    practica.save()
    return practica


# ---------------------------------------------------------------------------
# Informe
# ---------------------------------------------------------------------------

@transaction.atomic
def entregar_informe(practica, usuario, archivo, anexos=None):
    """RF-18, RF-23: entrega el informe (primera entrega o correccion).

    Firma de parametros coincide con la vista: (practica, usuario, archivo, anexos=None).
    """
    if practica.estado not in ("termino_notificado", "informe_pendiente"):
        raise ValidationError("Solo se puede entregar el informe desde termino notificado o con correcciones pendientes.")
    hoy = timezone.localdate()
    if practica.estado == "termino_notificado":
        if not practica.fecha_termino or hoy > practica.fecha_termino + timedelta(days=30):
            raise ValidationError("Se paso el plazo de 30 dias para entregar el informe.")
        adjuntar_documento(practica, "informe", archivo, usuario)
        if anexos:
            adjuntar_documento(practica, "anexos", anexos, usuario)
        practica.fecha_entrega_informe = hoy
        registrar_estado(practica, "informe_recibido", usuario=usuario, comentario="Informe entregado.")
    else:  # informe_pendiente
        if not practica.fecha_limite_correccion or hoy > practica.fecha_limite_correccion:
            raise ValidationError("Se paso el plazo de correccion del informe.")
        adjuntar_documento(practica, "informe", archivo, usuario)
        if anexos:
            adjuntar_documento(practica, "anexos", anexos, usuario)
        previa = practica.evaluaciones_informe.order_by("-numero").first()
        if previa is None:
            raise ValidationError("No hay evaluacion previa para corregir.")
        evaluacion = EvaluacionInforme.objects.create(
            practica=practica,
            rubrica=previa.rubrica,
            docente=previa.docente,
            numero=previa.numero + 1,
            estado="borrador",
            observaciones="",
        )
        for seccion in previa.rubrica.secciones.all():
            for indicador in seccion.indicadores.all():
                PuntajeIndicador.objects.create(
                    evaluacion=evaluacion, indicador=indicador, puntaje=None
                )
        registrar_estado(
            practica, "en_evaluacion", usuario=usuario, comentario="Informe corregido, nueva evaluacion."
        )
        if practica.docente and practica.docente.email:
            notificar(
                [practica.docente.email],
                f"Informe corregido para evaluar: {practica}",
                f"El estudiante ha entregado la version corregida del informe. "
                f"Revise la evaluacion #{evaluacion.numero}.",
                "informe_corregido",
                practica=practica,
            )
    return practica


@transaction.atomic
def formalizar_recepcion(practica, usuario):
    """RF-19: exige informe_recibido; si hoy >= encuesta_desde exige encuesta_respondida."""
    if practica.estado != "informe_recibido":
        raise ValidationError("Solo se puede formalizar la recepcion desde informe recibido.")
    hoy = timezone.localdate()
    if hoy >= practica.proceso.encuesta_desde and not practica.encuesta_respondida:
        raise ValidationError("La encuesta de percepcion es obligatoria para formalizar la recepcion.")
    practica.recepcion_formalizada = True
    practica.save()
    revisar_habilitacion(practica)
    return practica


def revisar_habilitacion(practica):
    """RF-19: si recepcion formalizada y supervisor respondio, define habilitacion o reprobacion.

    Si nota < minima -> reprobada (correos a estudiante y jefatura).
    Si nota >= minima -> habilitada para evaluacion (sin cambio de estado).
    Si el supervisor no responde, no hace nada.
    """
    if not practica.recepcion_formalizada:
        return
    if not EvaluacionSupervisor.objects.filter(
        practica=practica, respondida_en__isnull=False
    ).exists():
        return  # el supervisor aun no responde, el informe espera
    evsup = EvaluacionSupervisor.objects.get(practica=practica)
    nota_minima = practica.proceso.nota_minima
    if evsup.nota is not None and evsup.nota < nota_minima:
        registrar_estado(
            practica,
            "reprobada",
            comentario=f"Reprobada: nota del supervisor {evsup.nota} minima {nota_minima}.",
        )
        destinatarios = _destinatarios_unicos(
            [practica.estudiante.email], correos_con_permiso("practicas.resolver_practica")
        )
        notificar(
            destinatarios,
            f"Practica reprobada: {practica}",
            f"La practica fue reprobada porque la evaluacion del supervisor ({evsup.nota}) "
            f"esta por debajo del minimo ({nota_minima}).",
            "practica_reprobada",
            practica=practica,
        )
    # si nota >= minima: queda habilitada para evaluacion (sin cambio de estado)


# ---------------------------------------------------------------------------
# Asignacion de docente
# ---------------------------------------------------------------------------

@transaction.atomic
def asignar_docente(practica, docente, usuario):
    """RF-21: asigna docente, crea EvaluacionInforme borrador con puntajes vacios, pasa a en_evaluacion."""
    if practica.estado != "informe_recibido":
        raise ValidationError("Solo se puede asignar docente desde informe recibido.")
    if not practica.recepcion_formalizada:
        raise ValidationError("La recepcion del informe no esta formalizada.")
    if not EvaluacionSupervisor.objects.filter(
        practica=practica, respondida_en__isnull=False
    ).exists():
        raise ValidationError("El supervisor aun no ha respondido su evaluacion.")
    evsup = EvaluacionSupervisor.objects.get(practica=practica)
    if evsup.nota is None or evsup.nota < practica.proceso.nota_minima:
        raise ValidationError("La evaluacion del supervisor no alcanza la nota minima.")
    rubrica = Rubrica.objects.filter(activa=True).first()
    if not rubrica:
        raise ValidationError("No hay una rubrica activa.")
    if not docente.has_perm("practicas.evaluar_informe"):
        raise ValidationError("El docente no tiene permiso para evaluar informes.")
    practica.docente = docente
    practica.save()
    evaluacion = EvaluacionInforme.objects.create(
        practica=practica,
        rubrica=rubrica,
        docente=docente,
        numero=1,
        estado="borrador",
        observaciones="",
    )
    for seccion in rubrica.secciones.all():
        for indicador in seccion.indicadores.all():
            PuntajeIndicador.objects.create(
                evaluacion=evaluacion, indicador=indicador, puntaje=None
            )
    registrar_estado(
        practica, "en_evaluacion", usuario=usuario, comentario="Docente asignado, informe en evaluacion."
    )
    destinatarios = _destinatarios_unicos(
        [docente.email] if docente.email else [], [practica.estudiante.email]
    )
    notificar(
        destinatarios,
        f"Informe asignado para evaluar: {practica}",
        f"Se le ha asignado la evaluacion del informe de la practica {practica}.",
        "informe_asignado",
        practica=practica,
    )
    return practica


# ---------------------------------------------------------------------------
# Plazos, banner y consultas de reporte
# ---------------------------------------------------------------------------

def procesar_plazos(hoy=None):
    """RF-27: cancela plazos vencidos y envia recordatorios. Devuelve {canceladas, recordadas}."""
    if hoy is None:
        hoy = timezone.localdate()
    canceladas = 0
    recordadas = 0
    # (1) con_observaciones con fecha_limite_correccion < hoy -> cancelada
    for p in Practica.objects.filter(
        estado="con_observaciones", fecha_limite_correccion__lt=hoy
    ):
        registrar_estado(p, "cancelada", comentario="Plazo de correccion vencido.")
        canceladas += 1
    # (2) informe_pendiente con fecha_limite_correccion < hoy -> reprobada
    for p in Practica.objects.filter(
        estado="informe_pendiente", fecha_limite_correccion__lt=hoy
    ):
        registrar_estado(p, "reprobada", comentario="Plazo de correccion vencido.")
        canceladas += 1
    # (3) recordatorios
    for p in Practica.objects.exclude(
        estado__in=["borrador", "cancelada", "reprobada", "finalizada"]
    ):
        motivos = []
        if p.fecha_limite_correccion and 0 <= (p.fecha_limite_correccion - hoy).days <= 2:
            motivos.append(
                f"plazo de correccion vence en {(p.fecha_limite_correccion - hoy).days} dia(s)"
            )
        if (
            p.estado == "en_desarrollo"
            and p.fecha_termino
            and p.fecha_aviso_termino is None
            and (hoy - p.fecha_termino).days >= 8
        ):
            motivos.append(
                f"hacen {(hoy - p.fecha_termino).days} dias desde el termino sin notificar"
            )
        if p.estado == "termino_notificado" and p.fecha_termino:
            limite_entrega = p.fecha_termino + timedelta(days=30)
            if 0 <= (limite_entrega - hoy).days <= 5:
                motivos.append(
                    f"faltan {(limite_entrega - hoy).days} dia(s) para entregar el informe"
                )
        if motivos:
            notificar(
                [p.estudiante.email],
                f"Recordatorio de plazo: {p}",
                "Recordatorio: " + "; ".join(motivos) + ".",
                "recordatorio_plazo",
                practica=p,
            )
            recordadas += 1
    return {"canceladas": canceladas, "recordadas": recordadas}


@transaction.atomic
def registrar_banner(practica, usuario):
    """RF-24: exige finalizada; registrada_en_banner = True."""
    if practica.estado != "finalizada":
        raise ValidationError("Solo se puede registrar en banner una practica finalizada.")
    practica.registrada_en_banner = True
    practica.save()
    return practica


def resumen_por_etapa():
    """RF-25: cantidad de practicas por etapa y estado."""
    resumen = {
        n: {"nombre": ETAPA_NOMBRE[n], "estados": {}} for n in range(1, 8)
    }
    qs = Practica.objects.values("estado").annotate(total=models.Count("id"))
    for fila in qs:
        etapa = ETAPA_DE_ESTADO.get(fila["estado"])
        if etapa is None:
            continue
        resumen[etapa]["estados"][fila["estado"]] = fila["total"]
    return resumen


def plazos_por_vencer(dias=3):
    """RF-25: practicas con fecha limite de correccion o revision dentro de N dias."""
    hoy = timezone.localdate()
    limite = hoy + timedelta(days=dias)
    return (
        Practica.objects.filter(
            models.Q(fecha_limite_correccion__range=(hoy, limite))
            | models.Q(fecha_limite_revision__range=(hoy, limite))
        )
        .exclude(
            estado__in=["borrador", "cancelada", "reprobada", "finalizada"]
        )
        .distinct()
    )


def carga_docentes():
    """RF-25: evaluaciones en borrador por docente."""
    return (
        EvaluacionInforme.objects.filter(estado="borrador")
        .values(
            "docente__username",
            "docente__first_name",
            "docente__last_name",
            "docente__email",
        )
        .annotate(total=models.Count("id"))
        .order_by("docente__username")
    )


def promedio_notas():
    """RF-25: promedio de nota_final de las finalizadas."""
    resultado = Practica.objects.filter(
        estado="finalizada", nota_final__isnull=False
    ).aggregate(promedio=models.Avg("nota_final"))
    return resultado["promedio"]

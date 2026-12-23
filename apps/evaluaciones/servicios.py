"""Servicios de flujo de evaluaciones de Practicas IICG."""

import os
import uuid
from decimal import Decimal
from datetime import timedelta
from django.db import transaction
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.evaluaciones.models import (
    Rubrica,
    SeccionRubrica,
    IndicadorRubrica,
    EvaluacionInforme,
    PuntajeIndicador,
    EvaluacionSupervisor,
)
from apps.evaluaciones.importador import leer_rubrica, calcular_nota
from apps.practicas.models import Practica
from apps.practicas.servicios import (
    ETAPA_DE_ESTADO,
    registrar_estado,
    revisar_habilitacion,
    _destinatarios_unicos,
)
from apps.notificaciones.servicios import notificar, correos_con_permiso


@transaction.atomic
def importar_rubrica(archivo, usuario):
    """RF-20: solo .xlsx hasta 10 MB. Crea Rubrica, SeccionRubrica e IndicadorRubrica.

    Queda inactiva. Devuelve (rubrica, avisos).
    """
    nombre = getattr(archivo, "name", "") or ""
    if not nombre.lower().endswith(".xlsx"):
        raise ValidationError("El archivo debe ser .xlsx.")
    if getattr(archivo, "size", None) is not None and archivo.size > 10 * 1024 * 1024:
        raise ValidationError("El archivo excede los 10 MB permitidos.")
    try:
        archivo.seek(0)
    except Exception:
        pass
    rubrica_datos, avisos = leer_rubrica(archivo)
    if rubrica_datos is None:
        raise ValidationError("No se pudo leer la rubrica: " + " ".join(avisos))
    puntos = {n["puntos"] for n in rubrica_datos.get("niveles", [])}
    if puntos != {0, 1, 2}:
        raise ValidationError(
            "La rubrica debe tener exactamente los tres niveles 0, 1 y 2 puntos. "
            + " ".join(avisos)
        )
    try:
        archivo.seek(0)
    except Exception:
        pass
    rubrica = Rubrica.objects.create(
        nombre=rubrica_datos.get("titulo") or "Rubrica",
        carrera=rubrica_datos.get("carrera") or "",
        resultados_aprendizaje=rubrica_datos.get("resultados") or "",
        archivo=archivo,
        activa=False,
        creada_por=usuario,
    )
    orden_seccion = 0
    for s in rubrica_datos["secciones"]:
        orden_seccion += 1
        seccion = SeccionRubrica.objects.create(
            rubrica=rubrica,
            orden=orden_seccion,
            tipo=s.get("tipo") or "",
            ponderacion=Decimal(str(s.get("ponderacion") or 0)),
        )
        orden_ind = 0
        for i in s["indicadores"]:
            orden_ind += 1
            descripciones = i.get("descripciones", {})
            IndicadorRubrica.objects.create(
                seccion=seccion,
                orden=orden_ind,
                resultado_aprendizaje=i.get("ra") or "",
                apartado=i.get("apartado") or "",
                indicador=i.get("indicador") or "",
                criterio=i.get("criterio") or "",
                descripcion_0=descripciones.get(0) or "",
                descripcion_1=descripciones.get(1) or "",
                descripcion_2=descripciones.get(2) or "",
            )
    return rubrica, avisos


def activar_rubrica(rubrica, usuario):
    """RF-20: deja activa la rubrica y desactiva las demas."""
    Rubrica.objects.update(activa=False)
    rubrica.activa = True
    rubrica.save()
    return rubrica


def estructura_rubrica(rubrica):
    """Diccionario para calcular_nota (niveles y secciones con indicadores en orden)."""
    return {
        "niveles": [{"puntos": 0}, {"puntos": 1}, {"puntos": 2}],
        "secciones": [
            {
                "tipo": s.tipo,
                "ponderacion": float(s.ponderacion),
                "indicadores": [{"id": i.id} for i in s.indicadores.all()],
            }
            for s in rubrica.secciones.all()
        ],
    }


@transaction.atomic
def guardar_puntajes(evaluacion, puntajes, observaciones, usuario):
    """RF-22: puntajes = {id_indicador: 0/1/2/vacio}. Exige borrador y del docente."""
    if evaluacion.estado != "borrador":
        raise ValidationError("Solo se pueden guardar puntajes en una evaluacion en borrador.")
    if evaluacion.docente_id != usuario.id:
        raise ValidationError("La evaluacion no pertenece al docente autenticado.")
    evaluacion.observaciones = observaciones or ""
    evaluacion.save()
    indicador_ids = set(
        evaluacion.rubrica.secciones.values_list("indicadores__id", flat=True)
    )
    for id_indicador, valor in puntajes.items():
        iid = int(id_indicador)
        if iid not in indicador_ids:
            raise ValidationError(f"El indicador {iid} no pertenece a la rubrica.")
        if valor in (None, ""):
            p = None
        else:
            p = int(valor)
            if p not in (0, 1, 2):
                raise ValidationError(f"El puntaje del indicador {iid} debe ser 0, 1 o 2.")
        PuntajeIndicador.objects.update_or_create(
            evaluacion=evaluacion,
            indicador_id=iid,
            defaults={"puntaje": p, "comentario": ""},
        )
    return evaluacion


@transaction.atomic
def enviar_evaluacion(evaluacion, usuario):
    """RF-22, RF-23, RNF-08: envia la evaluacion del informe."""
    if evaluacion.estado != "borrador":
        raise ValidationError("Solo se puede enviar una evaluacion en borrador.")
    if evaluacion.docente_id != usuario.id:
        raise ValidationError("La evaluacion no pertenece al docente autenticado.")
    todos = []
    for seccion in evaluacion.rubrica.secciones.all():
        todos.extend(seccion.indicadores.all())
    puntajes_qs = list(evaluacion.puntajes.all())
    if len(puntajes_qs) != len(todos) or any(p.puntaje is None for p in puntajes_qs):
        raise ValidationError("Todos los indicadores deben tener un puntaje antes de enviar.")
    estructura = estructura_rubrica(evaluacion.rubrica)
    puntaje_por_id = {p.indicador_id: p.puntaje for p in puntajes_qs}
    puntajes_por_seccion = []
    for seccion in estructura["secciones"]:
        pts = [puntaje_por_id.get(i["id"]) for i in seccion["indicadores"]]
        puntajes_por_seccion.append(pts)
    resultado = calcular_nota(
        estructura, puntajes_por_seccion, exigencia=float(evaluacion.rubrica.exigencia)
    )
    evaluacion.nota = resultado["nota"]
    evaluacion.porcentaje = resultado["porcentaje"]
    evaluacion.enviada_en = timezone.now()
    evaluacion.estado = "enviada"
    evaluacion.save()
    hoy = timezone.localdate()
    practica = evaluacion.practica
    if evaluacion.nota >= practica.proceso.nota_minima:
        cerrar_practica(practica)
    else:
        if evaluacion.numero == 1:
            practica.fecha_limite_correccion = hoy + timedelta(days=10)
            registrar_estado(
                practica,
                "informe_pendiente",
                usuario=usuario,
                comentario="Informe con correcciones.",
            )
            notificar(
                [practica.estudiante.email],
                f"Informe para corregir: {practica}",
                f"El informe fue evaluado con nota {evaluacion.nota} "
                f"(minima {practica.proceso.nota_minima}). "
                f"Observaciones: {evaluacion.observaciones or '-'}",
                "informe_con_correcciones",
                practica=practica,
            )
        else:
            registrar_estado(
                practica,
                "reprobada",
                usuario=usuario,
                comentario="Reprobada por segunda evaluacion insuficiente.",
            )
            destinatarios = _destinatarios_unicos(
                [practica.estudiante.email],
                correos_con_permiso("practicas.resolver_practica"),
            )
            notificar(
                destinatarios,
                f"Practica reprobada: {practica}",
                f"La practica fue reprobada tras la segunda evaluacion "
                f"(nota {evaluacion.nota}, minima {practica.proceso.nota_minima}).",
                "practica_reprobada",
                practica=practica,
            )
    return evaluacion


@transaction.atomic
def cerrar_practica(practica):
    """RF-24: nota_final = nota_informe*peso_informe/100 + nota_supervisor*peso_supervisor/100.

    Estado finalizada. Correo al estudiante con desglose y a secretaria.
    """
    ultima = (
        practica.evaluaciones_informe.filter(estado="enviada", nota__isnull=False)
        .order_by("-numero")
        .first()
    )
    if ultima is None:
        raise ValidationError("No hay una evaluacion de informe enviada con nota.")
    evsup = EvaluacionSupervisor.objects.filter(practica=practica).first()
    if evsup is None or evsup.nota is None:
        raise ValidationError("No hay evaluacion del supervisor con nota.")
    peso_inf = practica.proceso.peso_informe
    peso_sup = practica.proceso.peso_supervisor
    nota_final = round(
        ultima.nota * peso_inf / 100 + evsup.nota * peso_sup / 100, 1
    )
    practica.nota_final = nota_final
    registrar_estado(practica, "finalizada", comentario="Practica finalizada.")
    mensaje = (
        f"Practica finalizada con nota final {nota_final}.\n"
        f"Informe: {ultima.nota} (peso {peso_inf}%) | "
        f"Supervisor: {evsup.nota} (peso {peso_sup}%)."
    )
    notificar(
        [practica.estudiante.email],
        f"Practica finalizada: {practica}",
        mensaje,
        "practica_finalizada",
        practica=practica,
    )
    notificar(
        correos_con_permiso("practicas.gestionar_cierre"),
        f"Practica finalizada: {practica}",
        mensaje,
        "practica_finalizada",
        practica=practica,
    )
    return practica


def solicitar_evaluacion_supervisor(practica, usuario):
    """RF-16, RNF-06: pide evaluacion al supervisor si termino_notificado o posterior y no existe solicitud."""
    if ETAPA_DE_ESTADO.get(practica.estado, 0) < 5:
        raise ValidationError(
            "Solo se puede solicitar la evaluacion del supervisor desde termino notificado o posterior."
        )
    if EvaluacionSupervisor.objects.filter(practica=practica).exists():
        raise ValidationError("Ya existe una solicitud de evaluacion para esta practica.")
    token = str(uuid.uuid4())
    evaluacion = EvaluacionSupervisor.objects.create(practica=practica, token=token)
    sitio = os.environ.get("SITE_URL", "http://localhost:8000")
    enlace = f"{sitio}/supervisor/{token}/"
    notificar(
        [practica.supervisor.correo],
        f"Evaluacion de la practica: {practica}",
        f"Por favor evalue la competencia del estudiante en el siguiente enlace: {enlace}",
        "evaluacion_supervisor_solicitada",
        practica=practica,
    )
    return evaluacion


def responder_evaluacion_supervisor(token, datos):
    """RF-17, RNF-06: responde la evaluacion del supervisor por token."""
    try:
        evaluacion = EvaluacionSupervisor.objects.get(token=token)
    except EvaluacionSupervisor.DoesNotExist:
        raise ValidationError("El token de evaluacion no es valido.")
    if evaluacion.respondida_en is not None:
        raise ValidationError("Este enlace ya fue utilizado.")
    campos = [
        "comunicacion",
        "trabajo_equipo",
        "responsabilidad",
        "etica",
        "resolucion_problemas",
        "aprendizaje",
        "herramientas",
        "orientacion_logro",
    ]
    valores = []
    for c in campos:
        v = datos.get(c)
        if v is None:
            raise ValidationError(f"Falta la competencia {c}.")
        v = float(v)
        if v < 1.0 or v > 7.0:
            raise ValidationError(f"La competencia {c} debe estar entre 1.0 y 7.0.")
        valores.append(v)
        setattr(evaluacion, c, v)
    evaluacion.nota = round(sum(valores) / len(valores), 1)
    evaluacion.horas_confirmadas = bool(datos.get("horas_confirmadas"))
    evaluacion.comentarios = datos.get("comentarios") or ""
    evaluacion.respondida_en = timezone.now()
    evaluacion.save()
    notificar(
        correos_con_permiso("practicas.gestionar_cierre"),
        f"Evaluacion del supervisor respondida: {evaluacion.practica}",
        f"El supervisor respondio la evaluacion. Nota: {evaluacion.nota}.",
        "evaluacion_supervisor_respondida",
        practica=evaluacion.practica,
    )
    revisar_habilitacion(evaluacion.practica)
    return evaluacion

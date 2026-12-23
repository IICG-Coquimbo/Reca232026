from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.notificaciones.servicios import correos_con_permiso, notificar
from apps.practicas.models import Estado
from apps.practicas.servicios import (
    ETAPA_DE_ESTADO,
    registrar_estado,
    revisar_habilitacion,
)

from .importador import calcular_nota, leer_rubrica
from .models import (
    EvaluacionInforme,
    EvaluacionSupervisor,
    IndicadorRubrica,
    PuntajeIndicador,
    Rubrica,
    SeccionRubrica,
)

COMPETENCIAS = [
    "comunicacion",
    "trabajo_equipo",
    "responsabilidad",
    "etica",
    "resolucion_problemas",
    "aprendizaje",
    "herramientas",
    "orientacion_logro",
]


def _destinatarios(*listas):
    resultado = []
    for lista in listas:
        if isinstance(lista, str):
            lista = [lista]
        for correo in lista or []:
            if correo and correo not in resultado:
                resultado.append(correo)
    return resultado


def importar_rubrica(archivo, usuario):
    """RF-20: importa una rubrica .xlsx y crea Rubrica, secciones e indicadores."""
    if archivo is None:
        raise ValidationError("Debe adjuntar un archivo.")
    nombre = (getattr(archivo, "name", "") or "").lower()
    if not nombre.endswith(".xlsx"):
        raise ValidationError("La rubrica debe ser un archivo Excel (.xlsx).")
    tamano = getattr(archivo, "size", 0) or 0
    if tamano > 10 * 1024 * 1024:
        raise ValidationError("El archivo supera el tamano maximo de 10 MB.")

    archivo.seek(0)
    try:
        datos, avisos = leer_rubrica(archivo)
    except Exception as exc:
        raise ValidationError(f"No se pudo leer la rubrica: {exc}")
    finally:
        archivo.seek(0)

    if datos is None:
        raise ValidationError(avisos or ["No se pudo leer la rubrica."])
    niveles = {n.get("puntos") for n in datos.get("niveles") or []}
    if not {0, 1, 2}.issubset(niveles):
        avisos = list(avisos) + ["La rubrica debe tener los tres niveles 0, 1 y 2."]
        raise ValidationError(avisos)

    with transaction.atomic():
        rubrica = Rubrica.objects.create(
            nombre=datos.get("titulo") or "Rubrica",
            carrera=datos.get("carrera") or "",
            resultados_aprendizaje=datos.get("resultados") or "",
            archivo=archivo,
            activa=False,
            creada_por=usuario,
        )
        for seccion_datos in datos.get("secciones") or []:
            seccion = SeccionRubrica.objects.create(
                rubrica=rubrica,
                orden=seccion_datos.get("orden") or 0,
                tipo=seccion_datos.get("tipo") or "",
                ponderacion=Decimal(str(seccion_datos.get("ponderacion") or 0)),
            )
            for indicador_datos in seccion_datos.get("indicadores") or []:
                descripciones = indicador_datos.get("descripciones") or {}
                IndicadorRubrica.objects.create(
                    seccion=seccion,
                    orden=indicador_datos.get("orden") or 0,
                    resultado_aprendizaje=indicador_datos.get("ra") or "",
                    apartado=indicador_datos.get("apartado") or "",
                    indicador=indicador_datos.get("indicador") or "",
                    criterio=indicador_datos.get("criterio") or "",
                    descripcion_0=descripciones.get(0) or descripciones.get("0") or "",
                    descripcion_1=descripciones.get(1) or descripciones.get("1") or "",
                    descripcion_2=descripciones.get(2) or descripciones.get("2") or "",
                )
    return rubrica, avisos


def activar_rubrica(rubrica, usuario):
    """RF-20: deja activa la rubrica indicada y desactiva las demas."""
    with transaction.atomic():
        Rubrica.objects.exclude(pk=rubrica.pk).update(activa=False)
        rubrica.activa = True
        rubrica.save(update_fields=["activa"])
    return rubrica


def estructura_rubrica(rubrica):
    """RF-22: diccionario de niveles y secciones que espera calcular_nota."""
    secciones = []
    for seccion in rubrica.secciones.prefetch_related("indicadores").order_by("orden"):
        secciones.append(
            {
                "orden": seccion.orden,
                "tipo": seccion.tipo,
                "ponderacion": float(seccion.ponderacion),
                "indicadores": [
                    {
                        "id": indicador.id,
                        "orden": indicador.orden,
                        "indicador": indicador.indicador,
                        "criterio": indicador.criterio,
                        "descripcion_0": indicador.descripcion_0,
                        "descripcion_1": indicador.descripcion_1,
                        "descripcion_2": indicador.descripcion_2,
                    }
                    for indicador in seccion.indicadores.all()
                ],
            }
        )
    return {
        "niveles": [
            {"puntos": 0, "nombre": "0 puntos"},
            {"puntos": 1, "nombre": "1 punto"},
            {"puntos": 2, "nombre": "2 puntos"},
        ],
        "secciones": secciones,
    }


def guardar_puntajes(evaluacion, puntajes, observaciones, usuario):
    """RF-22: guarda el borrador de puntajes y observaciones de una evaluacion."""
    if evaluacion.estado != EvaluacionInforme.Estado.BORRADOR:
        raise ValidationError("Solo se pueden guardar puntajes de una evaluacion en borrador.")
    if evaluacion.docente_id != getattr(usuario, "id", None):
        raise ValidationError("La evaluacion no corresponde al docente.")

    normalizados = {}
    for clave, valor in (puntajes or {}).items():
        try:
            indicador_id = int(clave)
        except (TypeError, ValueError):
            raise ValidationError("Identificador de indicador invalido.")
        if valor in (None, ""):
            normalizados[indicador_id] = None
        else:
            try:
                numero = int(valor)
            except (TypeError, ValueError):
                raise ValidationError("El puntaje debe ser 0, 1 o 2.")
            if numero not in (0, 1, 2):
                raise ValidationError("El puntaje debe ser 0, 1 o 2.")
            normalizados[indicador_id] = numero

    with transaction.atomic():
        indicadores = IndicadorRubrica.objects.filter(
            seccion__rubrica=evaluacion.rubrica
        )
        for indicador in indicadores:
            PuntajeIndicador.objects.update_or_create(
                evaluacion=evaluacion,
                indicador=indicador,
                defaults={"puntaje": normalizados.get(indicador.id)},
            )
        evaluacion.observaciones = observaciones or ""
        evaluacion.save(update_fields=["observaciones"])


def enviar_evaluacion(evaluacion, usuario):
    """RF-22, RF-23, RNF-08: calcula la nota y cierra, observa o reprueba la practica."""
    if evaluacion.estado != EvaluacionInforme.Estado.BORRADOR:
        raise ValidationError("La evaluacion ya fue enviada.")
    if evaluacion.docente_id != getattr(usuario, "id", None):
        raise ValidationError("La evaluacion no corresponde al docente.")

    practica = evaluacion.practica
    puntajes_guardados = {
        puntaje.indicador_id: puntaje.puntaje
        for puntaje in evaluacion.puntajes.all()
    }
    puntajes_por_seccion = []
    for seccion in evaluacion.rubrica.secciones.prefetch_related("indicadores").order_by("orden"):
        fila = []
        for indicador in seccion.indicadores.all():
            puntaje = puntajes_guardados.get(indicador.id)
            if puntaje is None:
                raise ValidationError("Debe asignar puntaje a todos los indicadores.")
            fila.append(puntaje)
        puntajes_por_seccion.append(fila)

    estructura = estructura_rubrica(evaluacion.rubrica)
    try:
        resultado = calcular_nota(
            estructura,
            puntajes_por_seccion,
            exigencia=float(evaluacion.rubrica.exigencia),
        )
    except ValueError as exc:
        raise ValidationError(str(exc))

    nota = Decimal(str(resultado["nota"]))
    porcentaje = Decimal(str(resultado["porcentaje"]))
    hoy = timezone.localdate()

    with transaction.atomic():
        evaluacion.nota = nota
        evaluacion.porcentaje = porcentaje
        evaluacion.enviada_en = timezone.now()
        evaluacion.estado = EvaluacionInforme.Estado.ENVIADA
        evaluacion.save(update_fields=["nota", "porcentaje", "enviada_en", "estado"])

        if nota >= practica.proceso.nota_minima:
            cerrar_practica(practica)
        elif evaluacion.numero == 1:
            practica.fecha_limite_correccion = hoy + timedelta(days=10)
            practica.save(update_fields=["fecha_limite_correccion"])
            registrar_estado(practica, Estado.INFORME_PENDIENTE, usuario)
            observaciones = (evaluacion.observaciones or "").strip()
            cuerpo = (
                "Tu informe quedo pendiente. "
                f"Plazo para corregir: {practica.fecha_limite_correccion:%d-%m-%Y}."
            )
            if observaciones:
                cuerpo += f"\nObservaciones: {observaciones}"
            notificar(
                _destinatarios([practica.estudiante.email]),
                "Informe con observaciones",
                cuerpo,
                "informe_pendiente",
                practica=practica,
            )
        else:
            registrar_estado(practica, Estado.REPROBADA, usuario)
            destinatarios = _destinatarios(
                [practica.estudiante.email],
                correos_con_permiso("asignar_docente"),
            )
            notificar(
                destinatarios,
                "Practica reprobada",
                f"Tu informe fue reprobado con nota {nota}.",
                "practica_reprobada",
                practica=practica,
            )
    return resultado


def cerrar_practica(practica):
    """RF-24: calcula la nota final, finaliza la practica y envia el desglose."""
    evaluacion = (
        practica.evaluaciones_informe.filter(
            estado=EvaluacionInforme.Estado.ENVIADA,
            nota__isnull=False,
        )
        .order_by("-numero", "-creada")
        .first()
    )
    if evaluacion is None:
        raise ValidationError("No existe una evaluacion de informe enviada.")
    try:
        evaluacion_supervisor = practica.evaluacion_supervisor
    except EvaluacionSupervisor.DoesNotExist:
        raise ValidationError("No existe la evaluacion del supervisor.")
    if evaluacion_supervisor.nota is None:
        raise ValidationError("La evaluacion del supervisor no tiene nota.")

    proceso = practica.proceso
    nota_informe = evaluacion.nota
    nota_supervisor = evaluacion_supervisor.nota
    nota_final = (
        nota_informe * proceso.peso_informe / Decimal(100)
        + nota_supervisor * proceso.peso_supervisor / Decimal(100)
    ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)

    with transaction.atomic():
        practica.nota_final = nota_final
        practica.save(update_fields=["nota_final"])
        registrar_estado(practica, Estado.FINALIZADA)
        cuerpo = (
            f"Nota informe: {nota_informe} (peso {proceso.peso_informe}%)\n"
            f"Nota supervisor: {nota_supervisor} (peso {proceso.peso_supervisor}%)\n"
            f"Nota final: {nota_final}"
        )
        destinatarios = _destinatarios(
            [practica.estudiante.email],
            correos_con_permiso("gestionar_cierre"),
        )
        notificar(
            destinatarios,
            "Practica finalizada",
            cuerpo,
            "practica_finalizada",
            practica=practica,
        )
    return nota_final


def solicitar_evaluacion_supervisor(practica, usuario):
    """RF-16, RNF-06: crea el token unico y envia el enlace al supervisor."""
    etapa_termino = ETAPA_DE_ESTADO.get(Estado.TERMINO_NOTIFICADO, 5)
    if ETAPA_DE_ESTADO.get(practica.estado, 0) < etapa_termino:
        raise ValidationError(
            "La practica debe tener el termino notificado o un estado posterior."
        )
    if EvaluacionSupervisor.objects.filter(practica=practica).exists():
        raise ValidationError("Ya se solicito la evaluacion del supervisor.")

    token = str(uuid4())
    with transaction.atomic():
        evaluacion = EvaluacionSupervisor.objects.create(
            practica=practica,
            token=token,
        )
        site_url = getattr(settings, "SITE_URL", "http://localhost:8000").rstrip("/")
        enlace = f"{site_url}/supervisor/{token}/"
        notificar(
            _destinatarios([practica.supervisor.correo]),
            "Evaluacion de practica",
            f"Responda la evaluacion del practicante en este enlace: {enlace}",
            "evaluacion_supervisor",
            practica=practica,
        )
    return evaluacion


def responder_evaluacion_supervisor(token, datos):
    """RF-17, RNF-06: registra la respuesta del supervisor con enlace de un solo uso."""
    evaluacion = (
        EvaluacionSupervisor.objects.select_related("practica", "practica__proceso")
        .filter(token=token)
        .first()
    )
    if evaluacion is None:
        raise ValidationError("El enlace no existe o no es valido.")
    if evaluacion.respondida_en is not None:
        raise ValidationError("Este enlace ya fue utilizado.")

    datos = datos or {}
    competencias = {}
    for campo in COMPETENCIAS:
        valor = datos.get(campo)
        if valor in (None, ""):
            raise ValidationError("Debe responder todas las competencias.")
        try:
            numero = Decimal(str(valor))
        except (InvalidOperation, ValueError):
            raise ValidationError("Las competencias deben ser numeros entre 1.0 y 7.0.")
        if numero < Decimal("1.0") or numero > Decimal("7.0"):
            raise ValidationError("Cada competencia debe estar entre 1.0 y 7.0.")
        competencias[campo] = numero

    nota = (
        sum(competencias.values()) / Decimal(len(COMPETENCIAS))
    ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)

    with transaction.atomic():
        evaluacion.horas_confirmadas = bool(datos.get("horas_confirmadas"))
        for campo, valor in competencias.items():
            setattr(evaluacion, campo, valor)
        evaluacion.comentarios = datos.get("comentarios") or ""
        evaluacion.nota = nota
        evaluacion.respondida_en = timezone.now()
        evaluacion.save()
        notificar(
            _destinatarios(correos_con_permiso("gestionar_cierre")),
            "Evaluacion del supervisor respondida",
            f"El supervisor respondio la evaluacion de la practica {evaluacion.practica_id} con nota {nota}.",
            "evaluacion_supervisor_respondida",
            practica=evaluacion.practica,
        )
        revisar_habilitacion(evaluacion.practica)
    return evaluacion

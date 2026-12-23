"""Servicios de rubricas y evaluaciones de Practicas IICG."""

from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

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

COMPETENCIAS = (
    "comunicacion",
    "trabajo_equipo",
    "responsabilidad",
    "etica",
    "resolucion_problemas",
    "aprendizaje",
    "herramientas",
    "orientacion_logro",
)

MAX_ARCHIVO = 10 * 1024 * 1024


def _validar_xlsx(archivo):
    """Valida extension y tamano del archivo de rubrica."""
    if not archivo:
        raise ValidationError("Debe adjuntar el archivo de la rubrica.")
    nombre = (getattr(archivo, "name", "") or "").lower()
    if not nombre.endswith(".xlsx"):
        raise ValidationError("La rubrica debe ser un archivo Excel (.xlsx).")
    if (getattr(archivo, "size", 0) or 0) > MAX_ARCHIVO:
        raise ValidationError("El archivo supera el maximo de 10 MB.")


@transaction.atomic
def importar_rubrica(archivo, usuario):
    """Lee una rubrica Excel y crea Rubrica, secciones e indicadores.

    RF-20, RNF-01: solo .xlsx de hasta 10 MB; exige los niveles 0, 1 y 2.
    Queda inactiva. Devuelve (rubrica, avisos).
    """
    _validar_xlsx(archivo)
    archivo.seek(0)
    try:
        datos, avisos = leer_rubrica(archivo)
    except Exception as error:
        raise ValidationError(f"No se pudo leer la rubrica: {error}") from error
    finally:
        archivo.seek(0)

    if datos is None:
        raise ValidationError(avisos or ["No se pudo leer la rubrica."])

    niveles = {int(nivel["puntos"]) for nivel in datos.get("niveles", [])}
    if niveles != {0, 1, 2}:
        mensajes = list(avisos)
        mensajes.append(
            "La rubrica debe tener exactamente los niveles de 0, 1 y 2 puntos."
        )
        raise ValidationError(mensajes)

    rubrica = Rubrica.objects.create(
        nombre=(datos.get("titulo") or "Rubrica")[:200],
        carrera=(datos.get("carrera") or "")[:150],
        resultados_aprendizaje=datos.get("resultados") or "",
        archivo=archivo,
        creada_por=usuario,
        activa=False,
    )

    for seccion in datos.get("secciones", []):
        seccion_obj = SeccionRubrica.objects.create(
            rubrica=rubrica,
            orden=seccion.get("orden", 1),
            tipo=(seccion.get("tipo") or "")[:80],
            ponderacion=Decimal(str(seccion.get("ponderacion", 0))),
        )
        for indicador in seccion.get("indicadores", []):
            descripciones = indicador.get("descripciones", {})
            IndicadorRubrica.objects.create(
                seccion=seccion_obj,
                orden=indicador.get("orden", 1),
                resultado_aprendizaje=(indicador.get("ra") or "")[:250],
                apartado=(indicador.get("apartado") or "")[:150],
                indicador=indicador.get("indicador") or "",
                criterio=indicador.get("criterio") or "",
                descripcion_0=(
                    descripciones.get(0, descripciones.get("0", "")) or ""
                ),
                descripcion_1=(
                    descripciones.get(1, descripciones.get("1", "")) or ""
                ),
                descripcion_2=(
                    descripciones.get(2, descripciones.get("2", "")) or ""
                ),
            )

    return rubrica, avisos


@transaction.atomic
def activar_rubrica(rubrica, usuario):
    """Deja la rubrica activa y desactiva todas las demas.

    RF-20: solo una rubrica puede estar activa a la vez.
    """
    Rubrica.objects.exclude(pk=rubrica.pk).filter(activa=True).update(activa=False)
    rubrica.activa = True
    rubrica.save(update_fields=["activa"])
    return rubrica


def estructura_rubrica(rubrica):
    """Arma el diccionario que espera calcular_nota para una rubrica.

    RF-20, RF-22: niveles de 0 a 2 puntos y secciones con sus indicadores
    en orden.
    """
    secciones = []
    for seccion in rubrica.secciones.prefetch_related("indicadores").all():
        indicadores = sorted(seccion.indicadores.all(), key=lambda i: (i.orden, i.pk))
        secciones.append(
            {
                "id": seccion.pk,
                "orden": seccion.orden,
                "tipo": seccion.tipo,
                "ponderacion": float(seccion.ponderacion),
                "indicadores": [
                    {
                        "id": indicador.pk,
                        "orden": indicador.orden,
                        "resultado_aprendizaje": indicador.resultado_aprendizaje,
                        "apartado": indicador.apartado,
                        "indicador": indicador.indicador,
                        "criterio": indicador.criterio,
                        "descripciones": {
                            0: indicador.descripcion_0,
                            1: indicador.descripcion_1,
                            2: indicador.descripcion_2,
                        },
                    }
                    for indicador in indicadores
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


def _normalizar_puntaje(valor):
    """Convierte un puntaje de formulario a 0, 1, 2 o None."""
    if valor is None:
        return None
    if isinstance(valor, str) and not valor.strip():
        return None
    try:
        numero = Decimal(str(valor).strip())
    except Exception as error:
        raise ValidationError(
            "Los puntajes deben ser 0, 1, 2 o quedar en blanco."
        ) from error
    if numero not in (Decimal(0), Decimal(1), Decimal(2)):
        raise ValidationError("Los puntajes deben ser 0, 1, 2 o quedar en blanco.")
    return int(numero)


@transaction.atomic
def guardar_puntajes(evaluacion, puntajes, observaciones, usuario):
    """Guarda el borrador de puntajes y observaciones de una evaluacion.

    RF-22: exige que la evaluacion este en borrador y pertenezca al docente.
    """
    if evaluacion.estado != EvaluacionInforme.Estado.BORRADOR:
        raise ValidationError("Solo se pueden modificar evaluaciones en borrador.")
    if not usuario or evaluacion.docente_id != usuario.pk:
        raise ValidationError("La evaluacion no pertenece a este docente.")

    if not isinstance(puntajes, dict):
        raise ValidationError("Los puntajes recibidos no son validos.")

    ids_validos = set(
        IndicadorRubrica.objects.filter(
            seccion__rubrica=evaluacion.rubrica
        ).values_list("pk", flat=True)
    )
    for clave, valor in puntajes.items():
        try:
            indicador_id = int(clave)
        except (TypeError, ValueError) as error:
            raise ValidationError("El indicador del puntaje no es valido.") from error
        if indicador_id not in ids_validos:
            raise ValidationError("El indicador no pertenece a la rubrica evaluada.")
        PuntajeIndicador.objects.update_or_create(
            evaluacion=evaluacion,
            indicador_id=indicador_id,
            defaults={"puntaje": _normalizar_puntaje(valor)},
        )

    evaluacion.observaciones = observaciones or ""
    evaluacion.save(update_fields=["observaciones"])
    return evaluacion


def _puntajes_por_seccion(evaluacion, estructura):
    """Devuelve los puntajes en el orden de secciones e indicadores."""
    guardados = dict(
        evaluacion.puntajes.values_list("indicador_id", "puntaje")
    )
    por_seccion = []
    for seccion in estructura["secciones"]:
        valores = []
        for indicador in seccion["indicadores"]:
            valor = guardados.get(indicador["id"])
            if valor is None:
                raise ValidationError(
                    "Debe asignar un puntaje a todos los indicadores antes de enviar."
                )
            valores.append(valor)
        por_seccion.append(valores)
    return por_seccion


def _nota_decimal(valor):
    return Decimal(str(valor)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


@transaction.atomic
def enviar_evaluacion(evaluacion, usuario):
    """Calcula la nota del informe y envia la evaluacion.

    RF-22, RF-23, RNF-08: exige todos los indicadores con puntaje. Si aprueba
    cierra la practica; si la primera evaluacion no aprueba deja la practica
    con correcciones por 10 dias corridos; si la segunda no aprueba la
    reprueba.
    """
    if evaluacion.estado != EvaluacionInforme.Estado.BORRADOR:
        raise ValidationError("La evaluacion ya fue enviada.")
    if not usuario or evaluacion.docente_id != usuario.pk:
        raise ValidationError("La evaluacion no pertenece a este docente.")

    estructura = estructura_rubrica(evaluacion.rubrica)
    puntajes = _puntajes_por_seccion(evaluacion, estructura)
    try:
        resultado = calcular_nota(
            estructura,
            puntajes,
            exigencia=float(evaluacion.rubrica.exigencia),
        )
    except ValueError as error:
        raise ValidationError(str(error)) from error

    evaluacion.nota = _nota_decimal(resultado["nota"])
    evaluacion.porcentaje = Decimal(str(resultado["porcentaje"]))
    evaluacion.enviada_en = timezone.now()
    evaluacion.estado = EvaluacionInforme.Estado.ENVIADA
    evaluacion.save(
        update_fields=["nota", "porcentaje", "enviada_en", "estado"]
    )

    practica = evaluacion.practica
    practica.refresh_from_db()
    proceso = practica.proceso
    hoy = timezone.localdate()
    observaciones = (evaluacion.observaciones or "").strip()

    if evaluacion.nota >= proceso.nota_minima:
        cerrar_practica(practica)
    elif evaluacion.numero == 1:
        practica.fecha_limite_correccion = hoy + timedelta(days=10)
        practica.save(update_fields=["fecha_limite_correccion"])
        registrar_estado(
            practica,
            Estado.INFORME_PENDIENTE,
            usuario=usuario,
            comentario=observaciones or "Informe con correcciones.",
        )
        cuerpo = (
            f"El informe de tu practica quedo con correcciones. "
            f"Tienes 10 dias corridos para reenviarlo.\n\n"
            f"Observaciones: {observaciones or 'Sin observaciones adicionales.'}"
        )
        notificar(
            [practica.estudiante.email],
            "Informe de practica con correcciones",
            cuerpo,
            "informe_pendiente",
            practica,
        )
    else:
        registrar_estado(
            practica,
            Estado.REPROBADA,
            usuario=usuario,
            comentario=observaciones or "Informe reprobado.",
        )
        destinatarios = [practica.estudiante.email] + correos_con_permiso(
            "practicas.resolver_practica"
        )
        cuerpo = (
            f"La practica de {practica.estudiante.get_full_name() or practica.estudiante.username} "
            f"quedo reprobada tras la segunda evaluacion del informe.\n\n"
            f"Observaciones: {observaciones or 'Sin observaciones adicionales.'}"
        )
        notificar(
            destinatarios,
            "Practica reprobada",
            cuerpo,
            "practica_reprobada",
            practica,
        )
    return evaluacion


@transaction.atomic
def cerrar_practica(practica):
    """Calcula la nota final, finaliza la practica y avisa el desglose.

    RF-24: 70% informe y 30% supervisor por defecto, con un decimal; correo
    al estudiante y a secretaria.
    """
    proceso = practica.proceso
    evaluacion_informe = (
        practica.evaluaciones_informe.filter(
            estado=EvaluacionInforme.Estado.ENVIADA,
            nota__isnull=False,
        )
        .order_by("-numero", "-pk")
        .first()
    )
    if evaluacion_informe is None:
        raise ValidationError("No hay una evaluacion de informe enviada.")
    try:
        evaluacion_supervisor = practica.evaluacion_supervisor
    except EvaluacionSupervisor.DoesNotExist as error:
        raise ValidationError(
            "Falta la evaluacion del supervisor para cerrar la practica."
        ) from error
    if (
        evaluacion_supervisor.respondida_en is None
        or evaluacion_supervisor.nota is None
    ):
        raise ValidationError(
            "Falta la evaluacion del supervisor para cerrar la practica."
        )

    peso_informe = Decimal(proceso.peso_informe) / Decimal(100)
    peso_supervisor = Decimal(proceso.peso_supervisor) / Decimal(100)
    nota_final = (
        Decimal(evaluacion_informe.nota) * peso_informe
        + Decimal(evaluacion_supervisor.nota) * peso_supervisor
    ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)

    practica.nota_final = nota_final
    practica.save(update_fields=["nota_final"])
    registrar_estado(
        practica,
        Estado.FINALIZADA,
        comentario="Practica finalizada y nota final calculada.",
    )

    destinatarios = [practica.estudiante.email] + correos_con_permiso(
        "practicas.gestionar_cierre"
    )
    cuerpo = (
        f"La practica de {practica.estudiante.get_full_name() or practica.estudiante.username} "
        f"ha finalizado.\n\n"
        f"Nota del informe: {evaluacion_informe.nota:.1f} "
        f"(peso {proceso.peso_informe}%).\n"
        f"Nota del supervisor: {evaluacion_supervisor.nota:.1f} "
        f"(peso {proceso.peso_supervisor}%).\n"
        f"Nota final: {nota_final:.1f}."
    )
    notificar(
        destinatarios,
        "Practica finalizada",
        cuerpo,
        "practica_finalizada",
        practica,
    )
    return nota_final


@transaction.atomic
def solicitar_evaluacion_supervisor(practica, usuario):
    """Crea la solicitud de evaluacion del supervisor con un token unico.

    RF-16, RNF-06: envia al supervisor un enlace de un solo uso.
    """
    etapa_actual = ETAPA_DE_ESTADO.get(practica.estado, 0)
    if etapa_actual < ETAPA_DE_ESTADO[Estado.TERMINO_NOTIFICADO]:
        raise ValidationError(
            "La practica debe tener el termino notificado o una etapa posterior."
        )
    if EvaluacionSupervisor.objects.filter(practica=practica).exists():
        raise ValidationError("La evaluacion del supervisor ya fue solicitada.")

    from uuid import uuid4

    evaluacion = EvaluacionSupervisor.objects.create(
        practica=practica,
        token=str(uuid4()),
    )
    url = f"{settings.SITE_URL.rstrip('/')}/supervisor/{evaluacion.token}/"
    cuerpo = (
        f"Se solicita su evaluacion de competencias del estudiante "
        f"{practica.estudiante.get_full_name() or practica.estudiante.username}.\n\n"
        f"Responda usando este enlace unico: {url}\n\n"
        f"El enlace puede usarse una sola vez."
    )
    notificar(
        [practica.supervisor.correo],
        "Evaluacion de practica - enlace unico",
        cuerpo,
        "solicitud_supervisor",
        practica,
    )
    return evaluacion


@transaction.atomic
def responder_evaluacion_supervisor(token, datos):
    """Registra la evaluacion del supervisor y revisa la habilitacion.

    RF-17, RNF-06: el token debe existir y no haber sido usado; cada
    competencia va de 1.0 a 7.0 y la nota es su promedio con un decimal.
    """
    evaluacion = (
        EvaluacionSupervisor.objects.select_related(
            "practica",
            "practica__proceso",
            "practica__estudiante",
            "practica__supervisor",
        )
        .filter(token=token)
        .first()
    )
    if evaluacion is None:
        raise ValidationError("El enlace de evaluacion no existe o no es valido.")
    if evaluacion.respondida_en is not None:
        raise ValidationError("Este enlace de evaluacion ya fue utilizado.")

    if not isinstance(datos, dict):
        raise ValidationError("Los datos de la evaluacion no son validos.")

    valores = {}
    for competencia in COMPETENCIAS:
        valor = datos.get(competencia)
        if valor is None or (isinstance(valor, str) and not valor.strip()):
            raise ValidationError("Debe completar todas las competencias.")
        try:
            numero = Decimal(str(valor).strip())
        except Exception as error:
            raise ValidationError(
                "Cada competencia debe estar entre 1.0 y 7.0."
            ) from error
        if not (Decimal("1.0") <= numero <= Decimal("7.0")):
            raise ValidationError("Cada competencia debe estar entre 1.0 y 7.0.")
        valores[competencia] = numero.quantize(
            Decimal("0.1"), rounding=ROUND_HALF_UP
        )

    promedio = (
        sum(valores.values(), Decimal(0)) / Decimal(len(COMPETENCIAS))
    ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)

    evaluacion.horas_confirmadas = bool(datos.get("horas_confirmadas", False))
    for competencia, valor in valores.items():
        setattr(evaluacion, competencia, valor)
    evaluacion.comentarios = datos.get("comentarios") or ""
    evaluacion.nota = promedio
    evaluacion.respondida_en = timezone.now()
    evaluacion.save(
        update_fields=[
            "horas_confirmadas",
            *COMPETENCIAS,
            "comentarios",
            "nota",
            "respondida_en",
        ]
    )

    practica = evaluacion.practica
    notificar(
        correos_con_permiso("practicas.gestionar_cierre"),
        "Evaluacion del supervisor respondida",
        (
            f"El supervisor respondio la evaluacion de la practica de "
            f"{practica.estudiante.get_full_name() or practica.estudiante.username}. "
            f"Nota del supervisor: {evaluacion.nota:.1f}."
        ),
        "respuesta_supervisor",
        practica,
    )
    revisar_habilitacion(practica)
    return evaluacion

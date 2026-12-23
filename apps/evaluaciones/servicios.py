"""Logica de evaluaciones: rubricas, evaluacion del informe y del supervisor.

Funciones normales (no vistas) que implementan los requerimientos de
docs/reglas_flujo.md. Si una regla no se cumple se lanza
ValidationError con un mensaje en espanol.
"""
import os
from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.evaluaciones.importador import calcular_nota, leer_rubrica
from apps.evaluaciones.models import (
    EvaluacionInforme,
    EvaluacionSupervisor,
    IndicadorRubrica,
    PuntajeIndicador,
    Rubrica,
    SeccionRubrica,
)
from apps.notificaciones.servicios import correos_con_permiso, notificar
from apps.practicas import servicios as practicas_servicios
from apps.practicas.models import Estado, Practica

MAX_ARCHIVO = 10 * 1024 * 1024  # 10 MB (RNF-01)

COMPETENCIAS_SUPERVISOR = (
    "comunicacion",
    "trabajo_equipo",
    "responsabilidad",
    "etica",
    "resolucion_problemas",
    "aprendizaje",
    "herramientas",
    "orientacion_logro",
)


def _valor(estado):
    return getattr(estado, "value", estado)


def _usuario_valido(usuario):
    return usuario if usuario is not None and getattr(usuario, "is_authenticated", False) else None


def _reset_archivo(archivo):
    try:
        archivo.seek(0)
    except Exception:
        pass


def _descripcion(descripciones, puntos):
    if not descripciones:
        return ""
    if puntos in descripciones:
        return descripciones[puntos] or ""
    return descripciones.get(str(puntos)) or ""


def _a_bool(valor):
    if isinstance(valor, str):
        return valor.strip().lower() in ("1", "true", "on", "si", "sí", "yes")
    return bool(valor)


@transaction.atomic
def importar_rubrica(archivo, usuario):
    """Importa una rubrica desde Excel .xlsx de hasta 10 MB (RF-20).

    Usa leer_rubrica. Si devuelve None o la rubrica no tiene los tres
    niveles 0, 1 y 2 lanza ValidationError con los avisos. Crea Rubrica,
    SeccionRubrica e IndicadorRubrica (descripcion_0, _1 y _2). Queda
    inactiva. Devuelve (rubrica, avisos).
    """
    if archivo is None:
        raise ValidationError("Debe adjuntar la rúbrica en Excel (.xlsx).")
    nombre = (getattr(archivo, "name", "") or "").lower()
    if not nombre.endswith(".xlsx"):
        raise ValidationError("La rúbrica debe ser un archivo Excel (.xlsx).")
    tamano = getattr(archivo, "size", None)
    if tamano is not None and tamano > MAX_ARCHIVO:
        raise ValidationError("El archivo supera el tamaño máximo de 10 MB.")

    _reset_archivo(archivo)
    try:
        datos, avisos = leer_rubrica(archivo)
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError(f"No se pudo leer la rúbrica: {exc}")
    _reset_archivo(archivo)

    if datos is None:
        detalle = " ".join(avisos) if avisos else "Formato de rúbrica no reconocido."
        raise ValidationError(f"No se pudo interpretar la rúbrica. {detalle}")

    puntos = sorted({nivel["puntos"] for nivel in datos.get("niveles", [])})
    if puntos != [0, 1, 2]:
        detalle = " ".join(avisos) if avisos else ""
        mensaje = (
            "La rúbrica debe tener exactamente los tres niveles "
            "0, 1 y 2 puntos."
        )
        if detalle:
            mensaje += f" {detalle}"
        raise ValidationError(mensaje)

    rubrica = Rubrica.objects.create(
        nombre=(datos.get("titulo") or "Rúbrica")[:200],
        carrera=(datos.get("carrera") or "")[:150],
        resultados_aprendizaje=datos.get("resultados") or "",
        archivo=archivo,
        activa=False,
        creada_por=_usuario_valido(usuario),
    )
    for sec_data in datos.get("secciones", []):
        ponderacion = Decimal(str(sec_data.get("ponderacion", 0))).quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        )
        seccion = SeccionRubrica.objects.create(
            rubrica=rubrica,
            orden=sec_data.get("orden") or 0,
            tipo=(sec_data.get("tipo") or "")[:80],
            ponderacion=ponderacion,
        )
        for ind_data in sec_data.get("indicadores", []):
            descripciones = ind_data.get("descripciones") or {}
            IndicadorRubrica.objects.create(
                seccion=seccion,
                orden=ind_data.get("orden") or 0,
                resultado_aprendizaje=(ind_data.get("ra") or "")[:250],
                apartado=(ind_data.get("apartado") or "")[:150],
                indicador=ind_data.get("indicador") or "",
                criterio=ind_data.get("criterio") or "",
                descripcion_0=_descripcion(descripciones, 0),
                descripcion_1=_descripcion(descripciones, 1),
                descripcion_2=_descripcion(descripciones, 2),
            )
    return rubrica, avisos


@transaction.atomic
def activar_rubrica(rubrica, usuario=None):
    """Deja la rubrica activa y desactiva las demas (RF-20)."""
    Rubrica.objects.exclude(pk=rubrica.pk).filter(activa=True).update(activa=False)
    if not rubrica.activa:
        rubrica.activa = True
        rubrica.save(update_fields=["activa"])
    return rubrica


def estructura_rubrica(rubrica):
    """Arma el diccionario que espera calcular_nota.

    Incluye los niveles y las secciones con sus indicadores en orden.
    """
    niveles = [
        {
            "puntos": puntos,
            "nombre": f"{puntos} punto{'s' if puntos != 1 else ''}",
        }
        for puntos in (0, 1, 2)
    ]
    secciones = []
    for seccion in rubrica.secciones.order_by("orden"):
        indicadores = []
        for indicador in seccion.indicadores.order_by("orden"):
            indicadores.append(
                {
                    "id": indicador.id,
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
            )
        secciones.append(
            {
                "orden": seccion.orden,
                "tipo": seccion.tipo,
                "ponderacion": float(seccion.ponderacion),
                "indicadores": indicadores,
            }
        )
    return {"niveles": niveles, "secciones": secciones}


@transaction.atomic
def guardar_puntajes(evaluacion, puntajes, observaciones, usuario):
    """Guarda el borrador de puntajes por indicador (RF-22).

    puntajes es un diccionario {id de indicador: 0, 1, 2 o vacio}.
    Exige evaluacion en borrador y del docente.
    """
    if _valor(evaluacion.estado) != EvaluacionInforme.Estado.BORRADOR:
        raise ValidationError("La evaluación ya fue enviada; no se puede modificar.")
    if not (
        usuario is not None
        and getattr(usuario, "is_authenticated", False)
        and evaluacion.docente_id == usuario.pk
    ):
        raise ValidationError("La evaluación no pertenece al docente indicado.")

    indicadores_validos = set(
        IndicadorRubrica.objects.filter(
            seccion__rubrica=evaluacion.rubrica
        ).values_list("id", flat=True)
    )
    normalizados = {}
    for clave, valor in (puntajes or {}).items():
        try:
            indicador_id = int(clave)
        except (TypeError, ValueError):
            raise ValidationError("Identificador de indicador no válido.")
        if indicador_id not in indicadores_validos:
            raise ValidationError(
                "El indicador no pertenece a la rúbrica de esta evaluación."
            )
        if valor is None or valor == "":
            puntaje = None
        else:
            try:
                puntaje = int(valor)
            except (TypeError, ValueError):
                raise ValidationError("Los puntajes deben ser 0, 1 o 2.")
            if puntaje not in (0, 1, 2):
                raise ValidationError("Los puntajes deben ser 0, 1 o 2.")
        normalizados[indicador_id] = puntaje

    evaluacion.observaciones = observaciones or ""
    evaluacion.save(update_fields=["observaciones"])
    for indicador_id, puntaje in normalizados.items():
        PuntajeIndicador.objects.update_or_create(
            evaluacion=evaluacion,
            indicador_id=indicador_id,
            defaults={"puntaje": puntaje},
        )
    return evaluacion


@transaction.atomic
def enviar_evaluacion(evaluacion, usuario):
    """Envia la evaluacion del informe y calcula la nota (RF-22, RF-23, RNF-08)."""
    if _valor(evaluacion.estado) != EvaluacionInforme.Estado.BORRADOR:
        raise ValidationError("La evaluación ya fue enviada.")
    if not (
        usuario is not None
        and getattr(usuario, "is_authenticated", False)
        and evaluacion.docente_id == usuario.pk
    ):
        raise ValidationError("La evaluación no pertenece al docente indicado.")

    rubrica = evaluacion.rubrica
    indicadores = list(
        IndicadorRubrica.objects.filter(seccion__rubrica=rubrica)
    )
    if not indicadores:
        raise ValidationError("La rúbrica no tiene indicadores.")

    mapa_puntajes = dict(
        PuntajeIndicador.objects.filter(evaluacion=evaluacion).values_list(
            "indicador_id", "puntaje"
        )
    )
    for indicador in indicadores:
        if mapa_puntajes.get(indicador.id) is None:
            raise ValidationError(
                "Debe asignar puntaje a todos los indicadores antes de enviar."
            )

    estructura = estructura_rubrica(rubrica)
    puntajes_por_seccion = []
    for seccion in estructura["secciones"]:
        fila = []
        for indicador in seccion["indicadores"]:
            fila.append(mapa_puntajes[indicador["id"]])
        puntajes_por_seccion.append(fila)

    try:
        resultado = calcular_nota(
            estructura,
            puntajes_por_seccion,
            exigencia=float(rubrica.exigencia),
        )
    except ValueError as exc:
        raise ValidationError(str(exc))

    nota = Decimal(str(resultado["nota"])).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )
    porcentaje = Decimal(str(resultado["porcentaje"])).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )
    evaluacion.nota = nota
    evaluacion.porcentaje = porcentaje
    evaluacion.enviada_en = timezone.now()
    evaluacion.estado = EvaluacionInforme.Estado.ENVIADA
    evaluacion.save(
        update_fields=["nota", "porcentaje", "enviada_en", "estado"]
    )

    practica = evaluacion.practica
    proceso = practica.proceso
    nota_minima = Decimal(str(proceso.nota_minima))

    if nota >= nota_minima:
        cerrar_practica(practica)
    elif evaluacion.numero == 1:
        hoy = timezone.localdate()
        practica.fecha_limite_correccion = hoy + timedelta(days=10)
        practica.save(update_fields=["fecha_limite_correccion"])
        practicas_servicios.registrar_estado(
            practica,
            Estado.INFORME_PENDIENTE,
            usuario,
            comentario=evaluacion.observaciones or "Informe con observaciones",
        )
        cuerpo = (
            f"Su informe obtuvo nota {nota} y requiere correcciones. "
            f"El plazo de corrección vence el "
            f"{practica.fecha_limite_correccion:%d-%m-%Y}."
        )
        if evaluacion.observaciones:
            cuerpo += f"\nObservaciones: {evaluacion.observaciones}"
        notificar(
            [practica.estudiante.email],
            "Informe de práctica con observaciones",
            cuerpo,
            "informe_pendiente",
            practica,
        )
    else:
        practicas_servicios.registrar_estado(
            practica,
            Estado.REPROBADA,
            usuario,
            comentario=(
                f"Informe reprobado tras corrección con nota {nota}."
            ),
        )
        destinatarios = [
            practica.estudiante.email
        ] + correos_con_permiso("practicas.resolver_practica")
        cuerpo = (
            f"El informe corregido obtuvo nota {nota}, inferior a la nota "
            f"mínima {nota_minima}. La práctica queda reprobada."
        )
        if evaluacion.observaciones:
            cuerpo += f"\nObservaciones: {evaluacion.observaciones}"
        notificar(
            destinatarios,
            "Práctica reprobada",
            cuerpo,
            "practica_reprobada",
            practica,
        )
    return evaluacion


@transaction.atomic
def cerrar_practica(practica):
    """Calcula la nota final y finaliza la practica (RF-24).

    nota_final = nota informe x peso_informe / 100 +
                 nota supervisor x peso_supervisor / 100 (un decimal).
    Envia el desglose al estudiante y a secretaria.
    """
    evaluacion = (
        practica.evaluaciones_informe.filter(
            estado=EvaluacionInforme.Estado.ENVIADA,
            nota__isnull=False,
        )
        .order_by("-numero", "-id")
        .first()
    )
    if evaluacion is None:
        raise ValidationError("No hay una evaluación de informe enviada.")
    try:
        evaluacion_supervisor = practica.evaluacion_supervisor
    except EvaluacionSupervisor.DoesNotExist:
        raise ValidationError("Falta la evaluación del supervisor.")
    if (
        evaluacion_supervisor.respondida_en is None
        or evaluacion_supervisor.nota is None
    ):
        raise ValidationError("El supervisor aún no ha respondido su evaluación.")

    proceso = practica.proceso
    nota_informe = Decimal(str(evaluacion.nota))
    nota_supervisor = Decimal(str(evaluacion_supervisor.nota))
    peso_informe = Decimal(str(proceso.peso_informe))
    peso_supervisor = Decimal(str(proceso.peso_supervisor))
    parte_informe = nota_informe * peso_informe / Decimal("100")
    parte_supervisor = nota_supervisor * peso_supervisor / Decimal("100")
    nota_final = (parte_informe + parte_supervisor).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )

    practica.nota_final = nota_final
    practica.save(update_fields=["nota_final"])
    practicas_servicios.registrar_estado(
        practica,
        Estado.FINALIZADA,
        usuario=None,
        comentario=f"Nota final {nota_final}.",
    )

    destinatarios = [
        practica.estudiante.email
    ] + correos_con_permiso("practicas.gestionar_cierre")
    cuerpo = (
        f"Nota informe: {nota_informe} x {proceso.peso_informe}% = "
        f"{parte_informe:.1f}\n"
        f"Nota supervisor: {nota_supervisor} x {proceso.peso_supervisor}% = "
        f"{parte_supervisor:.1f}\n"
        f"Nota final: {nota_final}"
    )
    notificar(
        destinatarios,
        "Práctica finalizada",
        cuerpo,
        "practica_finalizada",
        practica,
    )
    return nota_final


@transaction.atomic
def solicitar_evaluacion_supervisor(practica, usuario):
    """Crea la solicitud de evaluacion del supervisor con token unico (RF-16)."""
    estados_permitidos = {
        Estado.TERMINO_NOTIFICADO,
        Estado.INFORME_RECIBIDO,
        Estado.EN_EVALUACION,
        Estado.INFORME_PENDIENTE,
    }
    if _valor(practica.estado) not in estados_permitidos:
        raise ValidationError(
            "Solo se puede solicitar la evaluación del supervisor desde el "
            "término notificado o una etapa posterior."
        )
    if EvaluacionSupervisor.objects.filter(practica=practica).exists():
        raise ValidationError(
            "Ya se solicitó la evaluación del supervisor para esta práctica."
        )

    evaluacion = EvaluacionSupervisor.objects.create(
        practica=practica, token=str(uuid4())
    )
    site_url = (
        getattr(settings, "SITE_URL", None)
        or os.environ.get("SITE_URL", "http://localhost:8000")
    )
    enlace = f"{site_url.rstrip('/')}/supervisor/{evaluacion.token}/"
    notificar(
        [practica.supervisor.correo],
        "Evaluación de práctica del supervisor",
        f"Estimado/a {practica.supervisor.nombre}, la secretaría solicita "
        "su evaluación de competencias del estudiante. Responda en el "
        f"siguiente enlace único: {enlace}",
        "evaluacion_supervisor_solicitada",
        practica,
    )
    return evaluacion


@transaction.atomic
def responder_evaluacion_supervisor(token, datos):
    """Registra la respuesta del supervisor usando su enlace unico (RF-17)."""
    evaluacion = (
        EvaluacionSupervisor.objects.select_related(
            "practica", "practica__proceso", "practica__empresa"
        )
        .filter(token=token)
        .first()
        if token
        else None
    )
    if evaluacion is None:
        raise ValidationError("El enlace de evaluación no es válido.")
    if evaluacion.respondida_en is not None:
        raise ValidationError("Este enlace ya fue utilizado.")

    datos = datos or {}
    valores = {}
    for campo in COMPETENCIAS_SUPERVISOR:
        bruto = datos.get(campo)
        if bruto is None or bruto == "":
            raise ValidationError(
                f"Debe evaluar la competencia «{campo.replace('_', ' ')}»."
            )
        try:
            valor = Decimal(str(bruto))
        except (InvalidOperation, TypeError, ValueError):
            raise ValidationError(
                f"Valor no válido para la competencia «{campo.replace('_', ' ')}»."
            )
        if valor < Decimal("1.0") or valor > Decimal("7.0"):
            raise ValidationError(
                f"La competencia «{campo.replace('_', ' ')}» debe estar entre 1.0 y 7.0."
            )
        valores[campo] = valor.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)

    for campo, valor in valores.items():
        setattr(evaluacion, campo, valor)
    evaluacion.horas_confirmadas = _a_bool(datos.get("horas_confirmadas"))
    evaluacion.comentarios = datos.get("comentarios") or ""
    evaluacion.nota = (
        sum(valores.values()) / Decimal(len(COMPETENCIAS_SUPERVISOR))
    ).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    evaluacion.respondida_en = timezone.now()
    evaluacion.save()

    notificar(
        correos_con_permiso("practicas.gestionar_cierre"),
        "Evaluación del supervisor respondida",
        "El supervisor de "
        f"{evaluacion.practica.empresa} respondió la evaluación con nota "
        f"{evaluacion.nota}.",
        "evaluacion_supervisor_respondida",
        evaluacion.practica,
    )
    practicas_servicios.revisar_habilitacion(evaluacion.practica)
    return evaluacion

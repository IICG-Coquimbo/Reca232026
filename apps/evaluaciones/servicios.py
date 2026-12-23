import os

from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.evaluaciones.importador import leer_rubrica
from apps.organizaciones.models import Empresa
from apps.cuentas.models import User


def importar_rubrica(archivo, usuario):
    """Importa una rubrica desde un archivo .xlsx.

    Solo acepta archivos .xlsx de hasta 10 MB.
    Usa leer_rubrica para parsear el archivo y crea los modelos:
    Rubrica, SeccionRubrica e IndicadorRubrica.

    Returns: (rubrica, avisos) - la rubrica queda inactiva.
    Lanza ValidationError si el formato no es válido o no tiene
    los tres niveles (0, 1, 2) requeridos (RF-20).
    """
    # Validar extensión y tamaño
    max_tamano = 10 * 1024 * 1024  # 10 MB
    nombre_archivo = getattr(archivo, "name", "")
    if not nombre_archivo.lower().endswith(".xlsx"):
        raise ValidationError(
            "El archivo debe tener extensión .xlsx"
        )
    if hasattr(archivo, "size") and archivo.size > max_tamano:
        raise ValidationError(
            "El archivo no puede superar los 10 MB. "
            f"Tamaño actual: {archivo.size / (1024 * 1024):.2f} MB"
        )

    # Parsear la rubrica usando la función del módulo de referencia
    rubrica, avisos = leer_rubrica(archivo)

    if rubrica is None:
        raise ValidationError(
            "No se pudo leer la rubrica.", code="invalid_rubric_format"
        )

    # Verificar que tenga los tres niveles (0, 1, 2) requeridos
    puntos_niveles = [n["puntos"] for n in rubrica["niveles"]]
    if sorted(puntos_niveles) != [0, 1, 2]:
        raise ValidationError(
            "La rubrica debe tener exactamente tres niveles: 0, 1 y 2 puntos. "
            f"Niveles encontrados: {puntos_niveles}. "
            "Formato de rubrica no compatible (RF-20).",
            code="invalid_rubric_levels",
        )

    # Crear la Rubrica en la base de datos (inactiva por defecto)
    usuario_obj = usuario if isinstance(usuario, User) else User.objects.get(pk=usuario)
    rubrica_modelo = Rubrica.objects.create(
        nombre=rubrica["titulo"],
        carrera=rubrica.get("carrera", ""),
        archivo=archivo,
        exigencia=0.60,  # valor por defecto
        activa=False,
        creada_por=usuario_obj,
    )

    # Crear Secciones y Indicadores
    for idx, seccion in enumerate(rubrica["secciones"], start=1):
        seccion_modelo = SeccionRubrica.objects.create(
            rubrica=rubrica_modelo,
            orden=seccion["orden"],
            tipo=seccion.get("tipo", ""),
            ponderacion=seccion["ponderacion"],
        )

        for idx_ind, indicador in enumerate(seccion["indicadores"], start=1):
            # Crear descripciones para los tres niveles (0, 1, 2)
            descripciones = indicador.get("descripciones", {})
            desc_0 = descripciones.get(0, "")
            desc_1 = descripciones.get(1, "")
            desc_2 = descripciones.get(2, "")

            IndicadorRubrica.objects.create(
                seccion=seccion_modelo,
                orden=indicador["orden"],
                resultado_aprendizaje=indicador.get("resultado_aprendizaje", ""),
                apartado=indicador.get("apartado", ""),
                indicador=indicador["indicador"],
                criterio=indicador.get("criterio", ""),
                descripcion_0=desc_0,
                descripcion_1=desc_1,
                descripcion_2=desc_2,
            )

    return rubrica_modelo, avisos
"""Lee una rubrica en Excel (formato de la Jefatura de Carrera) y calcula la nota.
Funciones puras, sin Django. Requiere: openpyxl.

    from apps.evaluaciones.importador import leer_rubrica, calcular_nota
    rubrica, avisos = leer_rubrica(archivo)          # estructura lista para guardar en la base
    resultado = calcular_nota(rubrica, puntajes)     # puntajes: lista por seccion de listas de puntos
"""

import re

import openpyxl

ENCABEZADOS = {
    "tipo": "tipo",
    "resultado de aprendizaje": "ra",
    "apartado": "apartado",
    "indicador": "indicador",
    "criterio": "criterio",
    "puntaje": "puntaje",
    "ponderación": "ponderacion",
    "ponderacion": "ponderacion",
    "puntaje total": "total",
}


def _txt(v):
    return "" if v is None else str(v).strip()


def _num(v):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def leer_rubrica(archivo):
    """Devuelve (rubrica, avisos). rubrica = {titulo, carrera, resultados, niveles, secciones}."""
    wb = openpyxl.load_workbook(archivo, data_only=False)
    ws = wb.worksheets[0]
    avisos = []
    # 1) fila de encabezados: la que tiene "Indicador" y "Criterio"
    fila_enc, cols, niveles = None, {}, []
    for fila in ws.iter_rows():
        textos = {c.column: _txt(c.value).lower() for c in fila if _txt(c.value)}
        if "indicador" in textos.values() and "criterio" in textos.values():
            fila_enc = fila[0].row
            for col, t in textos.items():
                m = re.search(r"\((\d+)\s*puntos?\)", t)
                if m:
                    niveles.append(
                        {
                            "col": col,
                            "puntos": int(m.group(1)),
                            "nombre": re.sub(
                                r"\s*\(.*", "", ws.cell(fila_enc, col).value
                            ).strip(),
                        }
                    )
                elif t in ENCABEZADOS:
                    cols[ENCABEZADOS[t]] = col
            break
    if not fila_enc:
        return None, [
            "No se encontró la fila de encabezados (columnas «Indicador» y «Criterio»)."
        ]
    for k in ("indicador", "criterio", "ponderacion"):
        if k not in cols:
            avisos.append(f"Falta la columna «{k}».")
    if len(niveles) < 2:
        avisos.append(
            "No se encontraron al menos dos columnas de nivel con puntos, por ejemplo «Bueno (2 puntos)»."
        )
    if avisos:
        return None, avisos
    niveles.sort(key=lambda n: n["puntos"])
    # 2) titulo y textos de cabecera
    cabecera = [
        _txt(c.value)
        for f in ws.iter_rows(max_row=fila_enc - 1)
        for c in f
        if _txt(c.value)
    ]
    titulo = next(
        (
            t
            for t in cabecera
            if t.upper().startswith("RÚBRICA") or t.upper().startswith("RUBRICA")
        ),
        cabecera[0] if cabecera else "Rúbrica",
    )
    carrera = next((t for t in cabecera if "Ingeniería" in t and t != titulo), "")
    resultados = next(
        (t for t in cabecera if t.lower().startswith("resultados de aprendizaje")), ""
    )
    # 3) secciones: una fila con ponderacion abre una seccion nueva
    secciones, actual = [], None
    tipo = apartado = ra = ""
    for fila in ws.iter_rows(min_row=fila_enc + 1):
        r = fila[0].row
        indicador = _txt(ws.cell(r, cols["indicador"]).value)
        if not indicador:
            continue
        if "tipo" in cols and _txt(ws.cell(r, cols["tipo"]).value):
            tipo = _txt(ws.cell(r, cols["tipo"]).value)
        if "ra" in cols and _txt(ws.cell(r, cols["ra"]).value):
            ra = _txt(ws.cell(r, cols["ra"]).value)
        if "apartado" in cols and _txt(ws.cell(r, cols["apartado"]).value):
            apartado = _txt(ws.cell(r, cols["apartado"]).value)
        pond = _num(ws.cell(r, cols["ponderacion"]).value)
        if pond is not None:
            actual = {
                "orden": len(secciones) + 1,
                "tipo": tipo,
                "ponderacion": pond,
                "indicadores": [],
            }
            secciones.append(actual)
        if actual is None:
            avisos.append(
                f"Fila {r}: hay un indicador antes de la primera ponderación."
            )
            continue
        descripciones = {n["puntos"]: _txt(ws.cell(r, n["col"]).value) for n in niveles}
        actual["indicadores"].append(
            {
                "orden": len(actual["indicadores"]) + 1,
                "ra": re.sub(r"^RA:\s*", "", ra),
                "apartado": apartado,
                "indicador": indicador,
                "criterio": _txt(ws.cell(r, cols["criterio"]).value),
                "descripciones": descripciones,
            }
        )
    if not secciones:
        return None, ["No se encontró ningún indicador."]
    suma = round(sum(s["ponderacion"] for s in secciones), 4)
    if abs(suma - 1) > 0.001:
        avisos.append(f"Las ponderaciones suman {suma}, no 1,0.")
    for s in secciones:
        for i in s["indicadores"]:
            for p, t in i["descripciones"].items():
                if not t:
                    avisos.append(
                        f"Indicador «{i['indicador'][:40]}»: falta la descripción del nivel de {p} puntos."
                    )
    return {
        "titulo": titulo,
        "carrera": carrera,
        "resultados": resultados,
        "niveles": [{"puntos": n["puntos"], "nombre": n["nombre"]} for n in niveles],
        "secciones": secciones,
    }, avisos


def calcular_nota(rubrica, puntajes, exigencia=0.6):
    """puntajes: lista (una por seccion) de listas de puntos (uno por indicador; None si falta).
    nota = 1 + 3*p/exigencia si p <= exigencia, y 4 + 3*(p-exigencia)/(1-exigencia) si p > exigencia (1,0 a 7,0).
    """
    maximo_nivel = max(n["puntos"] for n in rubrica["niveles"])
    ponderado = maximo = 0.0
    for sec, pts in zip(rubrica["secciones"], puntajes):
        if len(pts) != len(sec["indicadores"]) or any(p is None for p in pts):
            raise ValueError("Faltan puntajes por asignar.")
        if any(p < 0 or p > maximo_nivel for p in pts):
            raise ValueError("Hay un puntaje fuera del rango de la rúbrica.")
        ponderado += sum(pts) * sec["ponderacion"]
        maximo += maximo_nivel * len(pts) * sec["ponderacion"]
    p = ponderado / maximo
    nota = (
        1 + 3 * p / exigencia
        if p <= exigencia
        else 4 + 3 * (p - exigencia) / (1 - exigencia)
    )
    return {
        "ponderado": round(ponderado, 3),
        "maximo": round(maximo, 3),
        "porcentaje": round(100 * p, 1),
        "nota": round(nota, 1),
    }

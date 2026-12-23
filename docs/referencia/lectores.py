"""Lectores de los documentos Word de la practica (formato 2026).
Funciones puras, sin Django: reciben una ruta o un archivo y devuelven un diccionario
con los datos y una lista de avisos. Requiere: python-docx.

    from apps.practicas.lectores import leer_formulario, leer_plan
    datos, avisos = leer_formulario(archivo)
"""

import re
from datetime import date, datetime

import docx

MARCAS = {"x", "X", "✓", "✔", "☑", "☒"}
MESES = {
    m: i
    for i, m in enumerate(
        [
            "enero",
            "febrero",
            "marzo",
            "abril",
            "mayo",
            "junio",
            "julio",
            "agosto",
            "septiembre",
            "octubre",
            "noviembre",
            "diciembre",
        ],
        1,
    )
}

# texto de la opcion en el Word -> codigo que se guarda en la base de datos
COMO_CONSIGUIO = {
    "Publicación de ECIEM": "eciem",
    "Postulación directa": "directa",
    "Portal de empleo": "portal",
    "Red de contactos": "contactos",
    "Otro": "otro",
}
ACTIVIDADES = {
    "Agropecuaria": "agropecuaria",
    "Pesca": "pesca",
    "Minería": "mineria",
    "Industria manufacturera": "industria",
    "Electricidad": "electricidad",
    "Construcción": "construccion",
    "Comercio": "comercio",
    "Turismo": "turismo",
    "Transporte": "transporte",
    "Tecnologías de información": "ti",
    "Servicios financieros": "financieros",
    "Servicios profesionales": "profesionales",
    "Actividades inmobiliarias": "inmobiliarias",
    "Educación": "educacion",
    "Salud": "salud",
    "Administración pública": "administracion",
    "Otra": "otra",
}
TRABAJADORES = {
    "Micro": "micro",
    "Pequeña": "pequena",
    "Mediana": "mediana",
    "Grande": "grande",
}
NATURALEZA = {
    "Pública": "publica",
    "Privada": "privada",
    "Sin fines de lucro": "sin_fines",
}
MODALIDAD = {"Presencial": "presencial", "Online": "online", "Híbrida": "hibrida"}
GRUPOS = {  # texto que identifica el encabezado del grupo -> (clave, diccionario de opciones)
    "¿Cómo consiguió": ("como_consiguio", COMO_CONSIGUIO),
    "Actividad económica": ("actividad", ACTIVIDADES),
    "Número de trabajadores": ("trabajadores", TRABAJADORES),
    "Tamaño de la empresa": ("ventas", TRABAJADORES),
    "Naturaleza de la empresa": ("naturaleza", NATURALEZA),
    "Modalidad (marque": ("modalidad", MODALIDAD),
}
ETIQUETAS = [  # (inicio del texto de la etiqueta, clave)
    ("Nombre completo", "nombre"),
    ("RUT", "rut"),
    ("Teléfono de contacto", "telefono"),
    ("Teléfono", "telefono"),
    ("Correo institucional", "correo"),
    ("Correo electrónico", "correo"),
    ("Año de ingreso", "anio_ingreso"),
    ("Nivel de estudios", "nivel_estudios"),
    ("Nombre de la empresa", "nombre"),
    ("Dirección y ciudad", "direccion"),
    ("Cargo", "cargo"),
    ("Área o departamento", "area"),
    ("Modalidad de supervisión remota", "supervision_remota"),
    ("Plataforma de conexión", "plataforma"),
    ("Fecha de inicio", "fecha_inicio"),
    ("Fecha de término", "fecha_termino"),
    ("Total de horas", "total_horas"),
    ("Días de trabajo", "dias_trabajo"),
    ("Horario de trabajo", "horario"),
    ("Tiempo de colación", "colacion"),
    ("Fecha de presentación", "fecha_presentacion"),
    ("Empresa", "empresa"),
    ("Supervisor/a de práctica", "supervisor"),
]


def _filas(tabla):
    """Celdas distintas de cada fila (las celdas combinadas se repiten en python-docx)."""
    for fila in tabla.rows:
        celdas, prev = [], None
        for c in fila.cells:
            if c._tc is prev:
                continue
            prev = c._tc
            celdas.append(" ".join(c.text.split()))
        yield celdas


def _fecha(texto):
    t = (texto or "").strip().lower()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            pass
    m = re.match(r"(\d{1,2})\s+de\s+([a-záéíóú]+)\s+(?:de|del)\s+(\d{4})", t)
    if m and m.group(2) in MESES:
        return date(int(m.group(3)), MESES[m.group(2)], int(m.group(1)))
    return None


def _entero(texto):
    solo = re.sub(r"[^\d]", "", texto or "")
    return int(solo) if solo else None


def _etiqueta(texto):
    for inicio, clave in ETIQUETAS:
        if texto.startswith(inicio):
            return clave
    return None


def _abrir(archivo):
    return docx.Document(archivo)


def leer_formulario(archivo):
    """Formulario de Inscripcion. Devuelve (datos, avisos)."""
    d = _abrir(archivo)
    datos = {"estudiante": {}, "empresa": {}, "supervisor": {}, "practica": {}}
    avisos = []
    seccion, grupo = None, None
    for t in d.tables:
        for celdas in _filas(t):
            if not celdas or not any(celdas):
                continue
            if len(celdas) == 1:
                txt = celdas[0]
                m = re.match(r"(\d)\.\s", txt)
                if m:
                    seccion = {
                        "1": "estudiante",
                        "2": "practica",
                        "3": "empresa",
                        "4": "supervisor",
                        "5": "practica",
                    }.get(m.group(1))
                    grupo = (
                        ("como_consiguio", COMO_CONSIGUIO)
                        if m.group(1) == "2"
                        else None
                    )
                    continue
                for ini, g in GRUPOS.items():
                    if txt.startswith(ini):
                        grupo = g
                        break
                else:
                    if not txt.startswith("Solo para") and not txt.startswith(
                        "Temporalidad"
                    ):
                        grupo = None if grupo and not _es_opcion(celdas) else grupo
                continue
            if grupo and _es_opcion(celdas):
                _leer_opciones(celdas, grupo, datos, seccion, avisos)
                continue
            # etiqueta / valor (hasta dos pares por fila)
            for i in range(0, len(celdas) - 1, 2):
                clave = _etiqueta(celdas[i])
                if clave and seccion:
                    datos[seccion][clave] = celdas[i + 1].strip()
    return _normalizar_formulario(datos, avisos)


def _es_opcion(celdas):
    return (
        len(celdas) >= 2
        and (celdas[0] == "" or celdas[0] in MARCAS)
        and celdas[1] != ""
    )


def _leer_opciones(celdas, grupo, datos, seccion, avisos):
    clave, mapa = grupo
    destino = datos[
        {
            "como_consiguio": "practica",
            "actividad": "empresa",
            "trabajadores": "empresa",
            "ventas": "empresa",
            "naturaleza": "empresa",
            "modalidad": "practica",
        }[clave]
    ]
    marcadas = destino.setdefault("_marcadas_" + clave, [])
    i = 0
    while i + 1 < len(celdas):
        marca, texto = celdas[i], celdas[i + 1]
        codigo = next((v for k, v in mapa.items() if texto.startswith(k)), None)
        especificar = texto.endswith("(especificar):")
        if marca in MARCAS and codigo:
            marcadas.append(codigo)
        if especificar:
            if i + 2 < len(celdas) and celdas[i + 2]:
                destino[clave + "_otro"] = celdas[i + 2]
            i += 3
        else:
            i += 2


def _normalizar_formulario(datos, avisos):
    est, emp, sup, pra = (
        datos["estudiante"],
        datos["empresa"],
        datos["supervisor"],
        datos["practica"],
    )
    for clave, destino, nombre in (
        ("como_consiguio", pra, "¿Cómo consiguió su práctica?"),
        ("actividad", emp, "Actividad económica"),
        ("trabajadores", emp, "Número de trabajadores"),
        ("ventas", emp, "Tamaño por ventas"),
        ("naturaleza", emp, "Naturaleza de la empresa"),
        ("modalidad", pra, "Modalidad"),
    ):
        marc = destino.pop("_marcadas_" + clave, [])
        if len(marc) == 1:
            destino[clave] = marc[0]
        elif not marc:
            destino[clave] = ""
            avisos.append(f"No hay ninguna opción marcada en «{nombre}».")
        else:
            destino[clave] = ""
            avisos.append(f"Hay más de una opción marcada en «{nombre}».")
    if pra.get("como_consiguio") == "otro" and not pra.get("como_consiguio_otro"):
        avisos.append(
            "Marcó «Otro» en cómo consiguió la práctica, pero no lo especificó."
        )
    if emp.get("actividad") == "otra" and not emp.get("actividad_otro"):
        avisos.append("Marcó «Otra» actividad económica, pero no la especificó.")
    # fechas y horas
    for k in ("fecha_inicio", "fecha_termino"):
        f = _fecha(pra.get(k, ""))
        if pra.get(k) and not f:
            avisos.append(
                f"No se entiende la fecha de {k.replace('fecha_', '')}: «{pra[k]}» (use dd/mm/aaaa)."
            )
        pra[k] = f
    pra["total_horas"] = _entero(pra.get("total_horas"))
    if pra["total_horas"] is None:
        avisos.append("Falta el total de horas.")
    elif pra["total_horas"] < 420:
        avisos.append(
            f"El total de horas ({pra['total_horas']}) es menor que el mínimo de 420."
        )
    if (
        pra["fecha_inicio"]
        and pra["fecha_termino"]
        and pra["fecha_termino"] <= pra["fecha_inicio"]
    ):
        avisos.append("La fecha de término debe ser posterior a la de inicio.")
    if pra.get("modalidad") in ("online", "hibrida"):
        for k, n in (
            ("supervision_remota", "modalidad de supervisión remota"),
            ("plataforma", "plataforma de conexión"),
        ):
            if not pra.get(k):
                avisos.append(f"Modalidad {pra['modalidad']}: falta {n}.")
    # obligatorios
    for seccion, claves in (
        ("estudiante", ("nombre", "rut", "correo")),
        ("empresa", ("nombre", "rut", "direccion")),
        ("supervisor", ("nombre", "cargo", "correo")),
        ("practica", ("dias_trabajo", "horario")),
    ):
        for k in claves:
            if not datos[seccion].get(k):
                avisos.append(f"Falta el campo «{k}» de la sección {seccion}.")
    for k in ("correo",):
        if sup.get(k) and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", sup[k]):
            avisos.append("El correo del supervisor no parece válido.")
    if est.get("anio_ingreso"):
        est["anio_ingreso"] = _entero(est["anio_ingreso"])
    return datos, avisos


def leer_plan(archivo):
    """Plan de Practica. Devuelve (datos, avisos)."""
    d = _abrir(archivo)
    datos = {
        "estudiante": {},
        "practica": {},
        "objetivo_general": "",
        "objetivos": [],
        "actividades": [],
        "productos": [],
        "software": "",
    }
    avisos, seccion, ultimo = [], None, ""
    for t in d.tables:
        ultimo = ""
        for celdas in _filas(t):
            if not celdas or not any(celdas) and len(celdas) > 1:
                continue
            if len(celdas) == 1:
                txt = celdas[0]
                m = re.match(r"(\d)\.\s", txt)
                if m:
                    seccion = m.group(1)
                    ultimo = ""
                    continue
                if txt.startswith(
                    (
                        "Objetivo general",
                        "Objetivos específicos",
                        "Tareas principales",
                        "Entregables",
                        "Programas, sistemas",
                    )
                ):
                    ultimo = txt
                    continue
                if ultimo.startswith("Objetivo general"):
                    datos["objetivo_general"] = txt
                elif ultimo.startswith("Programas, sistemas"):
                    datos["software"] = txt
                ultimo = ""
                continue
            primero = celdas[0]
            if seccion == "3" and re.fullmatch(r"OE\d+", primero):
                if celdas[1]:
                    datos["objetivos"].append({"codigo": primero, "texto": celdas[1]})
            elif seccion == "4" and re.fullmatch(r"\d+", primero):
                if celdas[1]:
                    datos["actividades"].append({"codigo": primero, "texto": celdas[1]})
            elif seccion == "5" and re.fullmatch(r"P\d+", primero):
                if celdas[1]:
                    datos["productos"].append({"codigo": primero, "texto": celdas[1]})
            elif seccion in ("1", "2"):
                for i in range(0, len(celdas) - 1, 2):
                    clave = _etiqueta(celdas[i])
                    if clave:
                        destino = (
                            datos["estudiante"] if seccion == "1" else datos["practica"]
                        )
                        destino[clave] = celdas[i + 1].strip()
    pra = datos["practica"]
    for k in ("fecha_inicio", "fecha_termino"):
        f = _fecha(pra.get(k, ""))
        if pra.get(k) and not f:
            avisos.append(
                f"No se entiende la fecha de {k.replace('fecha_', '')}: «{pra[k]}»."
            )
        pra[k] = f
    pra["total_horas"] = _entero(pra.get("total_horas"))
    if pra["total_horas"] is not None and pra["total_horas"] < 420:
        avisos.append(
            f"El total de horas ({pra['total_horas']}) es menor que el mínimo de 420."
        )
    if not datos["objetivo_general"]:
        avisos.append("Falta el objetivo general.")
    if len(datos["objetivos"]) < 3:
        avisos.append(
            f"Se exigen al menos 3 objetivos específicos; hay {len(datos['objetivos'])}."
        )
    if not datos["actividades"]:
        avisos.append("No hay actividades.")
    else:
        for a in datos["actividades"]:
            if not re.search(r"OE\s*\d", a["texto"], re.I):
                avisos.append(
                    f"La actividad {a['codigo']} no indica a qué objetivo específico (OEn) se vincula."
                )
    if not datos["productos"]:
        avisos.append("No hay productos esperados.")
    if not datos["software"]:
        avisos.append("Falta el software y herramientas a utilizar.")
    return datos, avisos


def coinciden_fechas(formulario, plan):
    """Compara fechas y horas del formulario con las del plan. Devuelve lista de avisos."""
    a, b = formulario["practica"], plan["practica"]
    avisos = []
    for k, n in (
        ("fecha_inicio", "inicio"),
        ("fecha_termino", "término"),
        ("total_horas", "horas"),
    ):
        if a.get(k) and b.get(k) and a[k] != b[k]:
            avisos.append(
                f"El {n} del formulario ({a[k]}) no coincide con el del plan ({b[k]})."
            )
    return avisos

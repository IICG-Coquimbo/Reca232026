from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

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

ETAPAS = [
    (1, "Preparacion"),
    (2, "Documentacion"),
    (3, "Revision"),
    (4, "Desarrollo"),
    (5, "Termino"),
    (6, "Informe"),
    (7, "Cierre"),
]

ETAPA_DE_ESTADO = {
    Estado.BORRADOR: 2,
    Estado.ENVIADA: 2,
    Estado.EN_REVISION: 3,
    Estado.CON_OBSERVACIONES: 3,
    Estado.RECHAZADA: 3,
    Estado.CANCELADA: 3,
    Estado.APROBADA: 3,
    Estado.AUTORIZADA: 3,
    Estado.EN_DESARROLLO: 4,
    Estado.TERMINO_NOTIFICADO: 5,
    Estado.INFORME_RECIBIDO: 6,
    Estado.EN_EVALUACION: 6,
    Estado.INFORME_PENDIENTE: 6,
    Estado.REPROBADA: 6,
    Estado.FINALIZADA: 7,
}

TRANSICIONES = {
    Estado.BORRADOR: {Estado.ENVIADA},
    Estado.ENVIADA: {Estado.EN_REVISION},
    Estado.EN_REVISION: {Estado.APROBADA, Estado.CON_OBSERVACIONES, Estado.RECHAZADA},
    Estado.CON_OBSERVACIONES: {Estado.ENVIADA, Estado.CANCELADA},
    Estado.APROBADA: {Estado.AUTORIZADA},
    Estado.AUTORIZADA: {Estado.EN_DESARROLLO},
    Estado.EN_DESARROLLO: {Estado.TERMINO_NOTIFICADO},
    Estado.TERMINO_NOTIFICADO: {Estado.INFORME_RECIBIDO},
    Estado.INFORME_RECIBIDO: {Estado.EN_EVALUACION, Estado.REPROBADA},
    Estado.EN_EVALUACION: {Estado.INFORME_PENDIENTE, Estado.FINALIZADA, Estado.REPROBADA},
    Estado.INFORME_PENDIENTE: {Estado.EN_EVALUACION, Estado.REPROBADA},
}


def _destinatarios(*listas):
    resultado = []
    for lista in listas:
        if isinstance(lista, str):
            lista = [lista]
        for correo in lista or []:
            if correo and correo not in resultado:
                resultado.append(correo)
    return resultado


def _validar_docx(archivo):
    nombre = (getattr(archivo, "name", "") or "").lower()
    if not nombre.endswith(".docx"):
        raise ValidationError("El archivo debe ser Word (.docx).")


def _nombre_usuario(usuario):
    return usuario.get_full_name() or usuario.username


def dias_habiles_despues(fecha, n):
    """Suma n dias habiles (lunes a viernes, sin feriados) a una fecha."""
    resultado = fecha
    sumados = 0
    while sumados < n:
        resultado += timedelta(days=1)
        if resultado.weekday() < 5:
            sumados += 1
    return resultado


def registrar_estado(practica, nuevo_estado, usuario=None, comentario=""):
    """RNF-03: valida la transicion, cambia el estado y crea HistorialEtapa."""
    permitidos = TRANSICIONES.get(practica.estado, set())
    if nuevo_estado not in permitidos:
        raise ValidationError(
            f"No se puede pasar la practica de {practica.get_estado_display()} a {nuevo_estado}."
        )
    with transaction.atomic():
        practica.estado = nuevo_estado
        practica.save(update_fields=["estado"])
        return HistorialEtapa.objects.create(
            practica=practica,
            estado=nuevo_estado,
            comentario=comentario or "",
            usuario=usuario,
        )


def adjuntar_documento(practica, tipo, archivo, usuario):
    """RNF-01: valida tipo y tamano del archivo y crea el Documento con su version."""
    tipos_validos = {valor for valor, _ in Documento.Tipo.choices}
    if tipo not in tipos_validos:
        raise ValidationError("Tipo de documento invalido.")
    if archivo is None:
        raise ValidationError("Debe adjuntar un archivo.")
    tamano = getattr(archivo, "size", 0) or 0
    if tamano > 10 * 1024 * 1024:
        raise ValidationError("El archivo supera el tamano maximo de 10 MB.")
    nombre = (getattr(archivo, "name", "") or "").lower()
    if tipo in (Documento.Tipo.FORMULARIO, Documento.Tipo.PLAN):
        if not nombre.endswith(".docx"):
            raise ValidationError("El formulario y el plan deben ser archivos Word (.docx).")
    elif tipo == Documento.Tipo.ANEXOS:
        if not (nombre.endswith(".pdf") or nombre.endswith(".zip")):
            raise ValidationError("Los anexos deben ser archivos PDF o ZIP.")
    else:
        if not nombre.endswith(".pdf"):
            raise ValidationError("Este documento debe ser un archivo PDF.")
        archivo.seek(0)
        cabecera = archivo.read(5)
        archivo.seek(0)
        if cabecera != b"%PDF-":
            raise ValidationError("El archivo PDF no es valido.")
    version = Documento.objects.filter(practica=practica, tipo=tipo).count() + 1
    return Documento.objects.create(
        practica=practica,
        tipo=tipo,
        archivo=archivo,
        version=version,
        subido_por=usuario,
    )


def importar_formulario(usuario, archivo):
    """RF-03, RNF-07: lee el formulario Word, crea/actualiza el borrador y adjunta el archivo."""
    if not usuario.has_perm("practicas.add_practica"):
        raise ValidationError("No tiene permiso para importar el formulario.")
    _validar_docx(archivo)
    archivo.seek(0)
    datos, avisos = leer_formulario(archivo)
    archivo.seek(0)

    empresa_datos = datos.get("empresa") or {}
    supervisor_datos = datos.get("supervisor") or {}
    estudiante_datos = datos.get("estudiante") or {}
    practica_datos = datos.get("practica") or {}

    if not empresa_datos.get("rut") or not empresa_datos.get("nombre"):
        raise ValidationError("El formulario no indica la empresa (nombre y RUT).")
    if not supervisor_datos.get("correo") or not supervisor_datos.get("nombre"):
        raise ValidationError("El formulario no indica el supervisor (nombre y correo).")

    proceso = ProcesoAcademico.objects.filter(activo=True).order_by("-id").first()
    if proceso is None:
        raise ValidationError("No hay un proceso academico activo.")

    with transaction.atomic():
        empresa, _ = Empresa.objects.get_or_create(
            rut=empresa_datos["rut"],
            defaults={
                "nombre": empresa_datos.get("nombre") or "",
                "direccion": empresa_datos.get("direccion") or "",
                "telefono": empresa_datos.get("telefono") or "",
                "actividad": empresa_datos.get("actividad") or "",
                "actividad_otra": empresa_datos.get("actividad_otra")
                or empresa_datos.get("actividad_otro")
                or "",
                "trabajadores": empresa_datos.get("trabajadores") or "",
                "ventas": empresa_datos.get("ventas") or "",
                "naturaleza": empresa_datos.get("naturaleza") or "",
            },
        )
        supervisor, _ = Supervisor.objects.get_or_create(
            empresa=empresa,
            correo=supervisor_datos["correo"],
            defaults={
                "nombre": supervisor_datos.get("nombre") or "",
                "cargo": supervisor_datos.get("cargo") or "",
                "area": supervisor_datos.get("area") or "",
                "telefono": supervisor_datos.get("telefono") or "",
            },
        )

        perfil, creado = PerfilUsuario.objects.get_or_create(
            usuario=usuario,
            defaults={
                "rut": estudiante_datos.get("rut") or "",
                "telefono": estudiante_datos.get("telefono") or "",
                "anio_ingreso": estudiante_datos.get("anio_ingreso"),
                "nivel_estudios": estudiante_datos.get("nivel_estudios") or "",
            },
        )
        if not creado:
            cambios = False
            for campo in ("rut", "telefono", "nivel_estudios"):
                valor = estudiante_datos.get(campo) or ""
                if not getattr(perfil, campo) and valor:
                    setattr(perfil, campo, valor)
                    cambios = True
            if perfil.anio_ingreso is None and estudiante_datos.get("anio_ingreso") is not None:
                perfil.anio_ingreso = estudiante_datos.get("anio_ingreso")
                cambios = True
            if cambios:
                perfil.save()

        practica = (
            Practica.objects.filter(estudiante=usuario, estado=Estado.BORRADOR)
            .order_by("-creada")
            .first()
        )
        if practica is None:
            practica = Practica(estudiante=usuario, proceso=proceso, estado=Estado.BORRADOR)
        practica.proceso = proceso
        practica.empresa = empresa
        practica.supervisor = supervisor
        practica.como_consiguio = practica_datos.get("como_consiguio") or ""
        practica.como_consiguio_otro = practica_datos.get("como_consiguio_otro") or ""
        practica.modalidad = practica_datos.get("modalidad") or ""
        practica.supervision_remota = practica_datos.get("supervision_remota") or ""
        practica.plataforma = practica_datos.get("plataforma") or ""
        practica.fecha_inicio = practica_datos.get("fecha_inicio") or None
        practica.fecha_termino = practica_datos.get("fecha_termino") or None
        practica.total_horas = practica_datos.get("total_horas")
        practica.dias_trabajo = practica_datos.get("dias_trabajo") or ""
        practica.horario = practica_datos.get("horario") or ""
        practica.colacion = practica_datos.get("colacion") or ""
        practica.save()

        adjuntar_documento(practica, Documento.Tipo.FORMULARIO, archivo, usuario)

    return practica, avisos


def importar_plan(practica, archivo, usuario):
    """RF-04: lee el plan Word, reemplaza PlanPractica/ItemPlan y adjunta el archivo."""
    if practica.estado not in (Estado.BORRADOR, Estado.CON_OBSERVACIONES):
        raise ValidationError(
            "Solo se puede importar el plan en estado borrador o con observaciones."
        )
    _validar_docx(archivo)
    archivo.seek(0)
    datos, avisos = leer_plan(archivo)
    archivo.seek(0)
    datos_practica = datos.get("practica") or {}

    with transaction.atomic():
        PlanPractica.objects.filter(practica=practica).delete()
        plan = PlanPractica.objects.create(
            practica=practica,
            objetivo_general=datos.get("objetivo_general") or "",
            software=datos.get("software") or "",
            fecha_inicio=datos_practica.get("fecha_inicio") or None,
            fecha_termino=datos_practica.get("fecha_termino") or None,
            total_horas=datos_practica.get("total_horas"),
        )
        for item in datos.get("objetivos") or []:
            ItemPlan.objects.create(
                plan=plan,
                tipo=ItemPlan.Tipo.OBJETIVO,
                codigo=item.get("codigo") or "",
                texto=item.get("texto") or "",
            )
        for item in datos.get("actividades") or []:
            ItemPlan.objects.create(
                plan=plan,
                tipo=ItemPlan.Tipo.ACTIVIDAD,
                codigo=item.get("codigo") or "",
                texto=item.get("texto") or "",
            )
        for item in datos.get("productos") or []:
            ItemPlan.objects.create(
                plan=plan,
                tipo=ItemPlan.Tipo.PRODUCTO,
                codigo=item.get("codigo") or "",
                texto=item.get("texto") or "",
            )
        adjuntar_documento(practica, Documento.Tipo.PLAN, archivo, usuario)

        avisos = list(avisos) + coinciden_fechas(
            {
                "practica": {
                    "fecha_inicio": practica.fecha_inicio,
                    "fecha_termino": practica.fecha_termino,
                    "total_horas": practica.total_horas,
                }
            },
            datos,
        )
    return avisos


def enviar_postulacion(practica, usuario):
    """RF-05, RF-06, RF-10: valida requisitos y envia la postulacion."""
    if practica.estado not in (Estado.BORRADOR, Estado.CON_OBSERVACIONES):
        raise ValidationError(
            "La postulacion solo se puede enviar en estado borrador o con observaciones."
        )
    if practica.estudiante_id != usuario.id:
        raise ValidationError("La practica no pertenece a este usuario.")

    hoy = timezone.localdate()
    proceso = practica.proceso
    if hoy > proceso.fecha_limite_postulacion:
        raise ValidationError("Ha vencido el plazo de postulacion.")
    if practica.estado == Estado.CON_OBSERVACIONES:
        if not practica.fecha_limite_correccion or hoy > practica.fecha_limite_correccion:
            raise ValidationError("Ha vencido el plazo para corregir la postulacion.")

    inicio_minimo = dias_habiles_despues(hoy, proceso.dias_habiles_anticipacion)
    if not practica.fecha_inicio or practica.fecha_inicio < inicio_minimo:
        raise ValidationError(
            f"La fecha de inicio debe ser al menos {proceso.dias_habiles_anticipacion} dias habiles despues de hoy."
        )
    if (
        not practica.fecha_termino
        or not practica.fecha_inicio
        or practica.fecha_termino <= practica.fecha_inicio
    ):
        raise ValidationError("La fecha de termino debe ser posterior a la fecha de inicio.")
    if practica.total_horas is None or practica.total_horas < proceso.horas_minimas:
        raise ValidationError(
            f"La practica debe tener al menos {proceso.horas_minimas} horas."
        )

    try:
        plan = practica.plan
    except PlanPractica.DoesNotExist:
        raise ValidationError("Debe importar el plan de practica antes de enviar.")
    if not (plan.objetivo_general or "").strip():
        raise ValidationError("El plan debe tener un objetivo general.")
    if plan.items.filter(tipo=ItemPlan.Tipo.OBJETIVO).count() < 3:
        raise ValidationError("El plan debe tener al menos 3 objetivos especificos.")
    if not plan.items.filter(tipo=ItemPlan.Tipo.ACTIVIDAD).exists():
        raise ValidationError("El plan debe tener al menos una actividad.")
    if not plan.items.filter(tipo=ItemPlan.Tipo.PRODUCTO).exists():
        raise ValidationError("El plan debe tener al menos un producto.")
    if (
        practica.fecha_inicio,
        practica.fecha_termino,
        practica.total_horas,
    ) != (plan.fecha_inicio, plan.fecha_termino, plan.total_horas):
        raise ValidationError("Las fechas y horas de la practica deben coincidir con las del plan.")
    if not practica.documentos.filter(tipo=Documento.Tipo.FORMULARIO_FIRMADO).exists():
        raise ValidationError("Falta adjuntar el formulario firmado en PDF.")
    if not practica.documentos.filter(tipo=Documento.Tipo.PLAN_FIRMADO).exists():
        raise ValidationError("Falta adjuntar el plan firmado en PDF.")

    with transaction.atomic():
        practica.fecha_recepcion = hoy
        practica.save(update_fields=["fecha_recepcion"])
        registrar_estado(practica, Estado.ENVIADA, usuario)
        estudiante = practica.estudiante
        destinatarios = _destinatarios(
            [estudiante.email], correos_con_permiso("recibir_practica")
        )
        notificar(
            destinatarios,
            "Postulacion enviada",
            f"{_nombre_usuario(estudiante)} envio su postulacion de practica.",
            "postulacion_enviada",
            practica=practica,
        )


def recibir_practica(practica, usuario):
    """RF-08: recibir la postulacion, pasar a en_revision y fijar plazo de revision."""
    if practica.estado != Estado.ENVIADA:
        raise ValidationError("La practica debe estar enviada para recibirla.")
    hoy = timezone.localdate()
    with transaction.atomic():
        practica.fecha_limite_revision = dias_habiles_despues(hoy, 5)
        practica.save(update_fields=["fecha_limite_revision"])
        registrar_estado(practica, Estado.EN_REVISION, usuario)
        notificar(
            _destinatarios([practica.estudiante.email]),
            "Postulacion recibida",
            f"Tu postulacion fue recibida. Plazo de revision: {practica.fecha_limite_revision:%d-%m-%Y}.",
            "postulacion_recibida",
            practica=practica,
        )


def resolver_practica(practica, decision, comentario, usuario):
    """RF-09, RF-10: aprobar, observar o rechazar una postulacion en revision."""
    decision = str(decision)
    if decision not in (Estado.APROBADA, Estado.CON_OBSERVACIONES, Estado.RECHAZADA):
        raise ValidationError("Decision invalida.")
    if practica.estado != Estado.EN_REVISION:
        raise ValidationError("La practica debe estar en revision para resolverla.")
    comentario = (comentario or "").strip()
    if decision == Estado.CON_OBSERVACIONES and not comentario:
        raise ValidationError("Debe indicar un comentario cuando deja la postulacion con observaciones.")

    hoy = timezone.localdate()
    with transaction.atomic():
        if decision == Estado.CON_OBSERVACIONES:
            practica.fecha_limite_correccion = dias_habiles_despues(hoy, 10)
            practica.save(update_fields=["fecha_limite_correccion"])
        registrar_estado(practica, decision, usuario, comentario=comentario)
        cuerpo = f"Tu postulacion fue resuelta: {practica.get_estado_display()}."
        if comentario:
            cuerpo += f"\nComentario: {comentario}"
        notificar(
            _destinatarios([practica.estudiante.email]),
            "Resolucion de tu postulacion",
            cuerpo,
            "postulacion_resuelta",
            practica=practica,
        )


def enviar_carta(practica, archivo, usuario):
    """RF-11: adjunta la carta de aceptacion (PDF) y avisa al estudiante."""
    if practica.estado != Estado.APROBADA:
        raise ValidationError("Solo se puede enviar la carta a una practica aprobada.")
    with transaction.atomic():
        adjuntar_documento(practica, Documento.Tipo.CARTA, archivo, usuario)
        notificar(
            _destinatarios([practica.estudiante.email]),
            "Carta de aceptacion disponible",
            "La carta de aceptacion de tu practica ya esta disponible.",
            "carta_enviada",
            practica=practica,
        )


def subir_carta_firmada(practica, archivo, usuario):
    """RF-12: exige estado aprobada y la carta previa; adjunta carta firmada."""
    if practica.estado != Estado.APROBADA:
        raise ValidationError("Solo se puede subir la carta firmada en estado aprobada.")
    if not practica.documentos.filter(tipo=Documento.Tipo.CARTA).exists():
        raise ValidationError("Primero debe estar emitida la carta de aceptacion.")
    return adjuntar_documento(practica, Documento.Tipo.CARTA_FIRMADA, archivo, usuario)


def autorizar_inicio(practica, usuario):
    """RF-12: autoriza el inicio si la carta firmada llego hasta la fecha de inicio."""
    if practica.estado != Estado.APROBADA:
        raise ValidationError("Solo se puede autorizar el inicio de una practica aprobada.")
    hoy = timezone.localdate()
    if not practica.fecha_inicio:
        raise ValidationError("La practica no tiene fecha de inicio.")
    if hoy > practica.fecha_inicio:
        raise ValidationError("Ya paso la fecha de inicio de la practica.")
    carta = practica.documentos.filter(
        tipo=Documento.Tipo.CARTA_FIRMADA,
        fecha__date__lte=practica.fecha_inicio,
    ).exists()
    if not carta:
        raise ValidationError(
            "Falta la carta firmada recibida hasta la fecha de inicio."
        )
    with transaction.atomic():
        registrar_estado(practica, Estado.AUTORIZADA, usuario)
        notificar(
            _destinatarios([practica.estudiante.email]),
            "Inicio de practica autorizado",
            "Tu inicio de practica fue autorizado. Ya puedes registrar tu bitacora.",
            "inicio_autorizado",
            practica=practica,
        )


def guardar_bitacora(practica, datos, usuario):
    """RF-13: registra o actualiza la bitacora semanal de la practica."""
    if practica.estado not in (Estado.AUTORIZADA, Estado.EN_DESARROLLO):
        raise ValidationError(
            "La bitacora solo se puede registrar con la practica autorizada o en desarrollo."
        )
    hoy = timezone.localdate()
    if not practica.fecha_inicio or practica.fecha_inicio > hoy:
        raise ValidationError("La practica aun no ha iniciado.")
    try:
        semana = int(datos.get("semana"))
    except (TypeError, ValueError):
        raise ValidationError("Indique un numero de semana valido.")
    if semana <= 0:
        raise ValidationError("La semana debe ser mayor que 0.")
    try:
        horas = int(datos.get("horas"))
    except (TypeError, ValueError):
        raise ValidationError("Indique las horas de la semana.")
    if horas < 1 or horas > 60:
        raise ValidationError("Las horas de la semana deben estar entre 1 y 60.")
    fecha_inicio_semana = datos.get("fecha_inicio_semana")
    if not fecha_inicio_semana:
        raise ValidationError("La fecha de inicio de la semana es obligatoria.")

    with transaction.atomic():
        if practica.estado == Estado.AUTORIZADA:
            registrar_estado(practica, Estado.EN_DESARROLLO, usuario)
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


def notificar_termino(practica, usuario):
    """RF-14: verifica horas, notifica el termino y avisa a secretaria y estudiante."""
    if practica.estado != Estado.EN_DESARROLLO:
        raise ValidationError("La practica debe estar en desarrollo para notificar el termino.")
    hoy = timezone.localdate()
    if not practica.fecha_termino or hoy < practica.fecha_termino:
        raise ValidationError("Aun no llega la fecha de termino de la practica.")
    total = practica.bitacoras.aggregate(total=Sum("horas"))["total"] or 0
    if total < practica.proceso.horas_minimas:
        raise ValidationError(
            f"La bitacora suma {total} horas; se requieren {practica.proceso.horas_minimas}."
        )
    comentario = ""
    if hoy > practica.fecha_termino + timedelta(days=10):
        comentario = "Notificado fuera de plazo"
    with transaction.atomic():
        practica.fecha_aviso_termino = hoy
        practica.save(update_fields=["fecha_aviso_termino"])
        registrar_estado(practica, Estado.TERMINO_NOTIFICADO, usuario, comentario=comentario)
        destinatarios = _destinatarios(
            [practica.estudiante.email],
            correos_con_permiso("gestionar_cierre"),
        )
        notificar(
            destinatarios,
            "Termino de practica notificado",
            f"{_nombre_usuario(practica.estudiante)} notifico el termino de su practica.",
            "termino_notificado",
            practica=practica,
        )


def enviar_constancia(practica, archivo, usuario):
    """RF-15: adjunta la constancia de termino (PDF) y avisa al estudiante."""
    if practica.estado != Estado.TERMINO_NOTIFICADO:
        raise ValidationError("La practica debe tener el termino notificado.")
    with transaction.atomic():
        adjuntar_documento(practica, Documento.Tipo.CONSTANCIA, archivo, usuario)
        notificar(
            _destinatarios([practica.estudiante.email]),
            "Constancia de termino disponible",
            "La constancia de termino de tu practica ya esta disponible.",
            "constancia_enviada",
            practica=practica,
        )


def registrar_encuesta(practica, usuario):
    """RF-15: marca la encuesta de percepcion como respondida."""
    practica.encuesta_respondida = True
    practica.save(update_fields=["encuesta_respondida"])


def entregar_informe(practica, archivo, usuario, anexos=None):
    """RF-18, RF-23: entrega el informe o su correccion dentro del plazo."""
    if practica.estado not in (Estado.TERMINO_NOTIFICADO, Estado.INFORME_PENDIENTE):
        raise ValidationError(
            "El informe solo se puede entregar con termino notificado o informe pendiente."
        )
    hoy = timezone.localdate()
    with transaction.atomic():
        if practica.estado == Estado.TERMINO_NOTIFICADO:
            if not practica.fecha_termino or hoy > practica.fecha_termino + timedelta(days=30):
                raise ValidationError("Ha vencido el plazo de 30 dias para entregar el informe.")
            adjuntar_documento(practica, Documento.Tipo.INFORME, archivo, usuario)
            if anexos:
                adjuntar_documento(practica, Documento.Tipo.ANEXOS, anexos, usuario)
            practica.fecha_entrega_informe = hoy
            practica.save(update_fields=["fecha_entrega_informe"])
            registrar_estado(practica, Estado.INFORME_RECIBIDO, usuario)
        else:
            if not practica.fecha_limite_correccion or hoy > practica.fecha_limite_correccion:
                raise ValidationError("Ha vencido el plazo para corregir el informe.")
            anterior = (
                practica.evaluaciones_informe.filter(numero=1).order_by("-creada").first()
                or practica.evaluaciones_informe.order_by("-creada").first()
            )
            if anterior is None:
                raise ValidationError("No existe una evaluacion anterior para corregir.")
            adjuntar_documento(practica, Documento.Tipo.INFORME, archivo, usuario)
            if anexos:
                adjuntar_documento(practica, Documento.Tipo.ANEXOS, anexos, usuario)
            nueva = EvaluacionInforme.objects.create(
                practica=practica,
                rubrica=anterior.rubrica,
                docente=anterior.docente,
                numero=2,
                estado=EvaluacionInforme.Estado.BORRADOR,
            )
            indicadores = IndicadorRubrica.objects.filter(seccion__rubrica=anterior.rubrica)
            PuntajeIndicador.objects.bulk_create(
                [PuntajeIndicador(evaluacion=nueva, indicador=ind) for ind in indicadores]
            )
            registrar_estado(practica, Estado.EN_EVALUACION, usuario)
            notificar(
                _destinatarios([anterior.docente.email]),
                "Informe corregido recibido",
                f"{_nombre_usuario(practica.estudiante)} entrego su informe corregido.",
                "informe_reenviado",
                practica=practica,
            )


def formalizar_recepcion(practica, usuario):
    """RF-19: formaliza la recepcion del informe y revisa la habilitacion."""
    if practica.estado != Estado.INFORME_RECIBIDO:
        raise ValidationError("La practica debe tener el informe recibido.")
    hoy = timezone.localdate()
    if hoy >= practica.proceso.encuesta_desde and not practica.encuesta_respondida:
        raise ValidationError(
            "Debe registrar la encuesta de percepcion antes de formalizar la recepcion."
        )
    with transaction.atomic():
        practica.recepcion_formalizada = True
        practica.save(update_fields=["recepcion_formalizada"])
        revisar_habilitacion(practica)


def revisar_habilitacion(practica):
    """RF-19: si el supervisor respondio, reproba cuando su nota es menor a la minima."""
    if not practica.recepcion_formalizada:
        return
    try:
        evaluacion = practica.evaluacion_supervisor
    except EvaluacionSupervisor.DoesNotExist:
        return
    if evaluacion.respondida_en is None or evaluacion.nota is None:
        return
    if evaluacion.nota < practica.proceso.nota_minima:
        if practica.estado == Estado.REPROBADA:
            return
        with transaction.atomic():
            registrar_estado(
                practica,
                Estado.REPROBADA,
                None,
                "Evaluacion del supervisor bajo la nota minima.",
            )
            destinatarios = _destinatarios(
                [practica.estudiante.email],
                correos_con_permiso("asignar_docente"),
            )
            notificar(
                destinatarios,
                "Practica reprobada",
                f"La evaluacion del supervisor fue {evaluacion.nota}; la nota minima es {practica.proceso.nota_minima}.",
                "practica_reprobada",
                practica=practica,
            )


def asignar_docente(practica, docente, usuario):
    """RF-21: asigna docente, crea la evaluacion en borrador y pasa a en_evaluacion."""
    if practica.estado != Estado.INFORME_RECIBIDO:
        raise ValidationError("La practica debe tener el informe recibido.")
    if not practica.recepcion_formalizada:
        raise ValidationError("Primero debe formalizar la recepcion del informe.")
    try:
        evaluacion_supervisor = practica.evaluacion_supervisor
    except EvaluacionSupervisor.DoesNotExist:
        raise ValidationError("El supervisor aun no ha respondido su evaluacion.")
    if evaluacion_supervisor.respondida_en is None or evaluacion_supervisor.nota is None:
        raise ValidationError("El supervisor aun no ha respondido su evaluacion.")
    if evaluacion_supervisor.nota < practica.proceso.nota_minima:
        raise ValidationError("La evaluacion del supervisor es menor a la nota minima.")
    rubrica = Rubrica.objects.filter(activa=True).order_by("-creada").first()
    if rubrica is None:
        raise ValidationError("No hay una rubrica activa.")
    if not docente or not docente.has_perm("practicas.evaluar_informe"):
        raise ValidationError("El usuario seleccionado no tiene permiso para evaluar informes.")

    with transaction.atomic():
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
            [PuntajeIndicador(evaluacion=evaluacion, indicador=ind) for ind in indicadores]
        )
        registrar_estado(practica, Estado.EN_EVALUACION, usuario)
        destinatarios = _destinatarios(
            [docente.email, practica.estudiante.email]
        )
        notificar(
            destinatarios,
            "Docente evaluador asignado",
            f"Se asigno a {_nombre_usuario(docente)} para evaluar el informe de {_nombre_usuario(practica.estudiante)}.",
            "docente_asignado",
            practica=practica,
        )
    return evaluacion


def procesar_plazos(hoy=None):
    """RF-27: cancela/reprueba plazos vencidos y envia recordatorios proximos."""
    hoy = hoy or timezone.localdate()
    canceladas = 0
    reprobadas = 0
    recordadas = 0

    with transaction.atomic():
        for practica in list(
            Practica.objects.filter(
                estado=Estado.CON_OBSERVACIONES,
                fecha_limite_correccion__lt=hoy,
            )
        ):
            registrar_estado(
                practica,
                Estado.CANCELADA,
                None,
                "Plazo de correccion vencido.",
            )
            canceladas += 1

        for practica in list(
            Practica.objects.filter(
                estado=Estado.INFORME_PENDIENTE,
                fecha_limite_correccion__lt=hoy,
            )
        ):
            registrar_estado(
                practica,
                Estado.REPROBADA,
                None,
                "Plazo de correccion del informe vencido.",
            )
            reprobadas += 1

        limite_correccion = hoy + timedelta(days=2)
        for practica in list(
            Practica.objects.filter(
                estado__in=[Estado.CON_OBSERVACIONES, Estado.INFORME_PENDIENTE],
                fecha_limite_correccion__gte=hoy,
                fecha_limite_correccion__lte=limite_correccion,
            )
        ):
            dias = (practica.fecha_limite_correccion - hoy).days
            notificar(
                _destinatarios([practica.estudiante.email]),
                "Recordatorio de plazo de correccion",
                f"Te quedan {dias} dia(s) para corregir tu postulacion o informe.",
                "recordatorio_correccion",
                practica=practica,
            )
            recordadas += 1

        for practica in list(
            Practica.objects.filter(
                estado=Estado.EN_DESARROLLO,
                fecha_termino__isnull=False,
            )
        ):
            dias = (hoy - practica.fecha_termino).days
            if dias >= 8:
                notificar(
                    _destinatarios([practica.estudiante.email]),
                    "Recordatorio de notificacion de termino",
                    f"Han pasado {dias} dias desde la fecha de termino y aun no notificas el termino.",
                    "recordatorio_termino",
                    practica=practica,
                )
                recordadas += 1

        for practica in list(
            Practica.objects.filter(
                estado=Estado.TERMINO_NOTIFICADO,
                fecha_termino__isnull=False,
            )
        ):
            plazo = practica.fecha_termino + timedelta(days=30)
            dias = (plazo - hoy).days
            if 0 <= dias <= 5:
                notificar(
                    _destinatarios([practica.estudiante.email]),
                    "Recordatorio de entrega de informe",
                    f"Te quedan {dias} dia(s) para entregar tu informe de practica.",
                    "recordatorio_informe",
                    practica=practica,
                )
                recordadas += 1

    return {
        "canceladas": canceladas,
        "reprobadas": reprobadas,
        "recordadas": recordadas,
    }


def registrar_banner(practica, usuario):
    """RF-24: marca la practica finalizada como registrada en Banner."""
    if practica.estado != Estado.FINALIZADA:
        raise ValidationError("Solo se puede registrar en Banner una practica finalizada.")
    practica.registrada_en_banner = True
    practica.save(update_fields=["registrada_en_banner"])


def resumen_por_etapa():
    """RF-25: cantidad de practicas por etapa y estado."""
    conteos = {
        fila["estado"]: fila["cantidad"]
        for fila in Practica.objects.values("estado").annotate(cantidad=Count("id"))
    }
    resumen = {}
    for numero, nombre in ETAPAS:
        estados = []
        for codigo, etiqueta in Estado.choices:
            if ETAPA_DE_ESTADO.get(codigo) == numero:
                estados.append(
                    {
                        "estado": codigo,
                        "nombre": etiqueta,
                        "cantidad": conteos.get(codigo, 0),
                    }
                )
        resumen[numero] = {
            "etapa": numero,
            "nombre": nombre,
            "estados": estados,
            "total": sum(e["cantidad"] for e in estados),
        }
    return resumen


def plazos_por_vencer(dias=3):
    """RF-25: practicas con una fecha limite de correccion o revision por vencer."""
    hoy = timezone.localdate()
    limite = hoy + timedelta(days=dias)
    return (
        Practica.objects.filter(
            Q(
                fecha_limite_correccion__gte=hoy,
                fecha_limite_correccion__lte=limite,
            )
            | Q(
                fecha_limite_revision__gte=hoy,
                fecha_limite_revision__lte=limite,
            )
        )
        .distinct()
        .order_by("fecha_limite_correccion", "fecha_limite_revision")
    )


def carga_docentes():
    """RF-25: evaluaciones en borrador por docente."""
    filas = (
        EvaluacionInforme.objects.filter(estado=EvaluacionInforme.Estado.BORRADOR)
        .values(
            "docente_id",
            "docente__first_name",
            "docente__last_name",
            "docente__username",
        )
        .annotate(cantidad=Count("id"))
        .order_by("docente__username")
    )
    resultado = []
    for fila in filas:
        nombre = (
            f"{fila['docente__first_name']} {fila['docente__last_name']}".strip()
            or fila["docente__username"]
        )
        resultado.append(
            {
                "docente_id": fila["docente_id"],
                "docente": nombre,
                "cantidad": fila["cantidad"],
            }
        )
    return resultado


def promedio_notas():
    """RF-25: promedio de nota_final de las practicas finalizadas."""
    promedio = Practica.objects.filter(
        estado=Estado.FINALIZADA,
        nota_final__isnull=False,
    ).aggregate(promedio=Avg("nota_final"))["promedio"]
    if promedio is None:
        return None
    return float(promedio.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))

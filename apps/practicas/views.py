"""Vistas del flujo de practicas de Practicas IICG.

Todas las vistas son basadas en clases genericas. Las acciones delegan en
apps/practicas/servicios.py y apps/evaluaciones/servicios.py.
"""

import os
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef, Subquery, Sum
from django.forms.models import model_to_dict
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import DetailView, FormView, ListView, UpdateView

from apps.evaluaciones.models import EvaluacionSupervisor
from apps.evaluaciones.servicios import solicitar_evaluacion_supervisor
from apps.organizaciones.forms import EmpresaForm, SupervisorForm

from .forms import (
    AsignarDocenteForm,
    BitacoraForm,
    ConfirmarForm,
    ImportarWordForm,
    InformeForm,
    PracticaForm,
    ResolverForm,
    SubirPdfForm,
)
from .models import BitacoraSemana, Documento, Estado, Practica
from .servicios import (
    ETAPA_DE_ESTADO,
    adjuntar_documento,
    asignar_docente,
    autorizar_inicio,
    enviar_carta,
    enviar_constancia,
    enviar_postulacion,
    entregar_informe,
    formalizar_recepcion,
    guardar_bitacora,
    importar_formulario,
    importar_plan,
    notificar_termino,
    procesar_plazos,
    recibir_practica,
    registrar_banner,
    registrar_encuesta,
    resolver_practica,
)

ETAPAS = (
    (1, "Preparacion"),
    (2, "Documentacion"),
    (3, "Revision"),
    (4, "Desarrollo"),
    (5, "Termino"),
    (6, "Informe"),
    (7, "Cierre"),
)

ESTADOS_EDITABLES = (Estado.BORRADOR, Estado.CON_OBSERVACIONES)
ESTADOS_BITACORA = (Estado.AUTORIZADA, Estado.EN_DESARROLLO)
ESTADOS_CIERRE = (
    Estado.TERMINO_NOTIFICADO,
    Estado.INFORME_RECIBIDO,
    Estado.EN_EVALUACION,
    Estado.INFORME_PENDIENTE,
    Estado.REPROBADA,
    Estado.FINALIZADA,
)
ESTADOS_INFORME = (Estado.INFORME_RECIBIDO, Estado.EN_EVALUACION)


def _es_admin(user):
    """Indica si el usuario se trata como administrador para el flujo."""
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser or user.is_staff:
        return True
    return user.groups.filter(name="Administrador").exists()


def _filtrar_practicas_por_rol(qs, user):
    """Filtra el queryset de practicas segun el rol (RNF-02)."""
    if not user or not user.is_authenticated:
        return qs.none()
    if _es_admin(user):
        return qs
    grupos = set(user.groups.values_list("name", flat=True))
    if "Docente" in grupos:
        return qs.filter(docente=user)
    if "Estudiante" in grupos:
        return qs.filter(estudiante=user)
    if "Secretaria" in grupos or "Jefatura" in grupos:
        return qs.exclude(estado=Estado.BORRADOR)
    # Respaldo para usuarios creados con permisos directos en pruebas.
    if user.has_perm("practicas.evaluar_informe"):
        return qs.filter(docente=user)
    if (
        user.has_perm("practicas.recibir_practica")
        or user.has_perm("practicas.resolver_practica")
        or user.has_perm("practicas.gestionar_cierre")
        or user.has_perm("practicas.asignar_docente")
        or user.has_perm("practicas.gestionar_rubrica")
        or user.has_perm("practicas.ver_reportes")
    ):
        return qs.exclude(estado=Estado.BORRADOR)
    if user.has_perm("practicas.add_practica"):
        return qs.filter(estudiante=user)
    return qs.none()


def _queryset_practicas():
    """Queryset base con relaciones usadas en pantallas de detalle."""
    return Practica.objects.select_related(
        "estudiante",
        "estudiante__perfil",
        "empresa",
        "supervisor",
        "proceso",
        "docente",
    )


def _practica_visible(user, pk):
    """Obtiene una practica visible para el rol o lanza 404."""
    qs = _filtrar_practicas_por_rol(_queryset_practicas(), user)
    return get_object_or_404(qs, pk=pk)


def _practica_propia_accion(user, pk):
    """Practica sobre la que un estudiante actua; el admin puede todas."""
    qs = _filtrar_practicas_por_rol(_queryset_practicas(), user)
    if not _es_admin(user):
        qs = qs.filter(estudiante=user)
    return get_object_or_404(qs, pk=pk)


def _practica_propia_editable(user, pk):
    """Valida pertenencia y estado editable de la practica."""
    practica = _practica_propia_accion(user, pk)
    if not _es_admin(user) and practica.estado not in ESTADOS_EDITABLES:
        raise PermissionDenied(
            "La practica solo se puede editar en estado borrador o con observaciones."
        )
    return practica


def _puede_ver_contacto(user, practica):
    """RUT y telefono solo visibles para roles autorizados (RNF-02)."""
    if _es_admin(user):
        return True
    if practica.docente_id and practica.docente_id == user.pk:
        return True
    return bool(
        user.has_perm("practicas.recibir_practica")
        or user.has_perm("practicas.resolver_practica")
        or user.has_perm("practicas.asignar_docente")
    )


def _plazo(texto, fecha, hoy):
    """Arma el texto de un plazo para la barra de etapas."""
    if not fecha:
        return None
    dias = (fecha - hoy).days
    if dias > 0:
        detalle = f"Quedan {dias} dia(s)."
    elif dias == 0:
        detalle = "Vence hoy."
    else:
        detalle = f"Vencido hace {-dias} dia(s)."
    return {
        "texto": texto,
        "fecha": fecha,
        "dias": dias,
        "detalle": detalle,
        "urgente": dias <= 3,
    }


def _plazo_de_etapa(practica, etapa, hoy):
    """Plazo o referencia que corresponde a la etapa actual."""
    estado = practica.estado
    if etapa == 3:
        if estado == Estado.EN_REVISION and practica.fecha_limite_revision:
            return _plazo("Plazo de revision", practica.fecha_limite_revision, hoy)
        if (
            estado == Estado.CON_OBSERVACIONES
            and practica.fecha_limite_correccion
        ):
            return _plazo(
                "Plazo para corregir observaciones",
                practica.fecha_limite_correccion,
                hoy,
            )
    if etapa == 4:
        if estado == Estado.AUTORIZADA and practica.fecha_inicio:
            return _plazo("Fecha de inicio", practica.fecha_inicio, hoy)
        if estado == Estado.EN_DESARROLLO and practica.fecha_termino:
            return _plazo("Fecha de termino", practica.fecha_termino, hoy)
    if etapa == 6:
        if estado == Estado.TERMINO_NOTIFICADO and practica.fecha_termino:
            limite = practica.fecha_termino + timedelta(days=30)
            return _plazo("Plazo para entregar informe", limite, hoy)
        if (
            estado == Estado.INFORME_PENDIENTE
            and practica.fecha_limite_correccion
        ):
            return _plazo(
                "Plazo para corregir informe",
                practica.fecha_limite_correccion,
                hoy,
            )
        if estado == Estado.EN_EVALUACION:
            return {
                "texto": "En evaluacion por el docente",
                "fecha": None,
                "dias": None,
                "detalle": "",
                "urgente": False,
            }
    return None


def _armar_etapas(practica, hoy):
    """Arma la barra de las 7 etapas con la etapa actual destacada."""
    actual = ETAPA_DE_ESTADO.get(str(practica.estado), 1)
    etapas = []
    for numero, nombre in ETAPAS:
        plazo = _plazo_de_etapa(practica, numero, hoy) if numero == actual else None
        etapas.append(
            {
                "numero": numero,
                "nombre": nombre,
                "actual": numero == actual,
                "plazo": plazo,
            }
        )
    return actual, etapas


def _contexto_detalle(practica, user):
    """Contexto comun de las pantallas de detalle de una practica."""
    if practica is None:
        return {
            "practica": None,
            "puede_editar": False,
            "puede_operar": False,
            "puede_enviar": False,
            "puede_bitacora": False,
            "puede_notificar_termino": False,
            "puede_entregar_informe": False,
            "mostrar_contacto": False,
            "perfil_estudiante": None,
            "etapas": [],
            "etapa_actual": 0,
        }

    hoy = timezone.localdate()
    etapa_actual, etapas = _armar_etapas(practica, hoy)
    plan = getattr(practica, "plan", None)
    items = list(plan.items.order_by("pk")) if plan else []
    documentos = list(
        practica.documentos.select_related("subido_por").order_by("-fecha", "-pk")
    )
    historial = list(
        practica.historial.select_related("usuario").order_by("-fecha", "-pk")
    )
    total_bitacora = (
        practica.bitacoras.aggregate(total=Sum("horas"))["total"] or 0
    )
    evaluacion_supervisor = (
        EvaluacionSupervisor.objects.filter(practica=practica).first()
    )
    evaluaciones_informe = list(
        practica.evaluaciones_informe.select_related(
            "docente", "rubrica"
        ).order_by("numero", "pk")
    )
    mostrar_contacto = _puede_ver_contacto(user, practica)
    perfil = getattr(practica.estudiante, "perfil", None) if mostrar_contacto else None
    es_admin = _es_admin(user)
    es_propietario = practica.estudiante_id == user.pk
    puede_operar = es_admin or es_propietario

    return {
        "practica": practica,
        "plan": plan,
        "items_plan": items,
        "documentos": documentos,
        "historial": historial,
        "total_horas_bitacora": total_bitacora,
        "evaluacion_supervisor": evaluacion_supervisor,
        "evaluaciones_informe": evaluaciones_informe,
        "mostrar_contacto": mostrar_contacto,
        "perfil_estudiante": perfil,
        "etapas": etapas,
        "etapa_actual": etapa_actual,
        "puede_operar": puede_operar,
        "puede_editar": puede_operar and practica.estado in ESTADOS_EDITABLES,
        "puede_enviar": puede_operar and practica.estado in ESTADOS_EDITABLES,
        "puede_bitacora": puede_operar and practica.estado in ESTADOS_BITACORA,
        "puede_notificar_termino": (
            puede_operar and practica.estado == Estado.EN_DESARROLLO
        ),
        "puede_entregar_informe": (
            puede_operar
            and practica.estado
            in (Estado.TERMINO_NOTIFICADO, Estado.INFORME_PENDIENTE)
        ),
    }


def _agregar_errores_formulario(form, error):
    """Agrega los mensajes de un ValidationError al formulario."""
    mensajes = getattr(error, "messages", None) or [str(error)]
    for mensaje in mensajes:
        form.add_error(None, mensaje)


def _usuario_envio(user, practica):
    """Para el superusuario, enviar_postulacion exige al estudiante dueno."""
    if _es_admin(user) and practica.estudiante_id != user.pk:
        return practica.estudiante
    return user


def _practica_para_bitacora(user):
    """Practica propia en estado que permite registrar bitacora."""
    qs = Practica.objects.filter(estado__in=ESTADOS_BITACORA).select_related(
        "estudiante", "empresa"
    )
    if not _es_admin(user):
        qs = qs.filter(estudiante=user)
    return qs.order_by("-pk").first()


class _AccionMixin:
    """Contexto comun para las acciones del flujo (FormView)."""

    template_name = "practicas/accion_form.html"
    titulo = "Confirmar accion"
    descripcion = ""
    texto_boton = "Confirmar"
    cancel_url_name = None

    def get_cancel_url_kwargs(self):
        return {}

    def get_practica_contexto(self):
        getter = getattr(self, "get_practica", None)
        if callable(getter):
            return getter()
        return getattr(self, "practica", None)

    def get_cancel_url(self):
        if not self.cancel_url_name:
            return ""
        return reverse(self.cancel_url_name, kwargs=self.get_cancel_url_kwargs())

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.setdefault("titulo", self.titulo)
        context.setdefault("descripcion", self.descripcion)
        context.setdefault("texto_boton", self.texto_boton)
        context.setdefault("practica", self.get_practica_contexto())
        context.setdefault("cancel_url", self.get_cancel_url())
        if hasattr(self, "resultado"):
            context["resultado"] = self.resultado
        return context


class PracticaDetailView(
    PermissionRequiredMixin, LoginRequiredMixin, DetailView
):
    """Muestra la practica del estudiante, sus etapas y documentos (RF-07)."""

    model = Practica
    template_name = "practicas/practica_detail.html"
    permission_required = "practicas.add_practica"

    def get_object(self, queryset=None):
        qs = _queryset_practicas()
        if _es_admin(self.request.user):
            return qs.order_by("-pk").first()
        return qs.filter(estudiante=self.request.user).order_by("-pk").first()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(_contexto_detalle(self.object, self.request.user))
        return context


class PracticaImportarFormularioView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Lee el formulario Word y crea o actualiza un borrador (RF-03)."""

    permission_required = "practicas.add_practica"
    form_class = ImportarWordForm
    titulo = "Importar formulario de inscripcion"
    descripcion = (
        "Seleccione el Formulario de Inscripcion en Word (.docx). "
        "El sistema cargara los datos para que los revise en la pantalla siguiente."
    )
    texto_boton = "Importar formulario"
    cancel_url_name = "practicas:practica_detail"

    def get_success_url(self):
        return reverse("practicas:practica_editar", kwargs={"pk": self.practica.pk})

    def form_valid(self, form):
        archivo = form.cleaned_data["archivo"]
        try:
            practica, avisos = importar_formulario(self.request.user, archivo)
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        self.practica = practica
        for aviso in avisos or []:
            messages.warning(self.request, aviso)
        messages.success(
            self.request,
            "Formulario importado. Revise y complete los datos de la practica.",
        )
        return super().form_valid(form)


class PracticaEditarView(
    PermissionRequiredMixin, LoginRequiredMixin, SuccessMessageMixin, UpdateView
):
    """Edita modalidad, fechas, horas y datos de la practica (RF-03)."""

    permission_required = "practicas.change_practica"
    model = Practica
    form_class = PracticaForm
    template_name = "practicas/practica_form.html"
    success_message = "Datos de la practica actualizados correctamente."

    def get_object(self, queryset=None):
        return _practica_propia_editable(
            self.request.user, self.kwargs["pk"]
        )

    def get_success_url(self):
        return reverse("practicas:practica_detail")


class EmpresaEditarView(
    PermissionRequiredMixin, LoginRequiredMixin, SuccessMessageMixin, UpdateView
):
    """Edita la empresa y el supervisor de la practica (RF-03)."""

    permission_required = "practicas.change_practica"
    model = Practica
    form_class = EmpresaForm
    template_name = "practicas/empresa_form.html"
    success_message = "Empresa y supervisor actualizados correctamente."
    prefijo_empresa = "empresa"
    prefijo_supervisor = "supervisor"

    def get_object(self, queryset=None):
        self.practica = _practica_propia_editable(
            self.request.user, self.kwargs["pk"]
        )
        return self.practica

    def get_form(self, form_class=None):
        return EmpresaForm(
            instance=self.practica.empresa, prefix=self.prefijo_empresa
        )

    def get_context_data(self, **kwargs):
        if "form" not in kwargs:
            kwargs["form"] = self.get_form()
        if "supervisor_form" not in kwargs:
            kwargs["supervisor_form"] = SupervisorForm(
                instance=self.practica.supervisor,
                prefix=self.prefijo_supervisor,
            )
        context = super().get_context_data(**kwargs)
        context["practica"] = self.practica
        context["object"] = self.practica
        return context

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        empresa_prefijada = any(
            clave.startswith(f"{self.prefijo_empresa}-")
            for clave in request.POST
        )
        supervisor_prefijado = any(
            clave.startswith(f"{self.prefijo_supervisor}-")
            for clave in request.POST
        )

        empresa_form = EmpresaForm(
            request.POST,
            instance=self.practica.empresa,
            prefix=self.prefijo_empresa if empresa_prefijada else None,
        )
        if supervisor_prefijado:
            supervisor_form = SupervisorForm(
                request.POST,
                instance=self.practica.supervisor,
                prefix=self.prefijo_supervisor,
            )
        else:
            # Compatibilidad cuando se envia el formulario sin prefijos:
            # nombre y telefono se comparten con EmpresaForm.
            datos_supervisor = request.POST.copy()
            for campo in ("nombre", "telefono"):
                datos_supervisor[campo] = (
                    getattr(self.practica.supervisor, campo) or ""
                )
            supervisor_form = SupervisorForm(
                datos_supervisor, instance=self.practica.supervisor
            )

        if empresa_form.is_valid() and supervisor_form.is_valid():
            with transaction.atomic():
                empresa_form.save()
                supervisor_form.save()
            messages.success(request, self.success_message)
            return redirect(self.get_success_url())
        return self.render_to_response(
            self.get_context_data(
                form=empresa_form,
                supervisor_form=supervisor_form,
            )
        )

    def get_success_url(self):
        return reverse("practicas:practica_detail")


class PlanImportarView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Importa el Plan de Practica desde un archivo Word (RF-04)."""

    permission_required = "practicas.change_practica"
    form_class = ImportarWordForm
    titulo = "Importar Plan de Practica"
    descripcion = (
        "Seleccione el Plan de Practica en Word (.docx). Se reemplazara el plan "
        "anterior y se compararan sus fechas y horas con la practica."
    )
    texto_boton = "Importar plan"

    def get_practica(self):
        if not hasattr(self, "_practica"):
            self._practica = _practica_propia_accion(
                self.request.user, self.kwargs["pk"]
            )
        return self._practica

    def get_cancel_url_kwargs(self):
        return {"pk": self.get_practica().pk}

    def get_cancel_url(self):
        return reverse("practicas:practica_detail")

    def get_success_url(self):
        return reverse(
            "practicas:practica_editar", kwargs={"pk": self.get_practica().pk}
        )

    def form_valid(self, form):
        practica = self.get_practica()
        try:
            avisos = importar_plan(
                practica, form.cleaned_data["archivo"], self.request.user
            )
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        for aviso in avisos or []:
            messages.warning(self.request, aviso)
        messages.success(self.request, "Plan de Practica importado correctamente.")
        return super().form_valid(form)


class DocumentoSubirView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Adjunta un documento PDF firmado o respaldo (RF-05, RF-12, RF-15)."""

    permission_required = "practicas.change_practica"
    form_class = SubirPdfForm
    titulo = "Adjuntar documento"
    descripcion = (
        "Seleccione el tipo de documento y el archivo PDF firmado. "
        "El archivo no puede superar 10 MB."
    )
    texto_boton = "Adjuntar documento"

    def get_practica(self):
        if not hasattr(self, "_practica"):
            self._practica = _practica_propia_accion(
                self.request.user, self.kwargs["pk"]
            )
        return self._practica

    def get_cancel_url(self):
        return reverse("practicas:practica_detail")

    def get_success_url(self):
        return reverse("practicas:practica_detail")

    def form_valid(self, form):
        practica = self.get_practica()
        try:
            adjuntar_documento(
                practica,
                form.cleaned_data["tipo"],
                form.cleaned_data["archivo"],
                self.request.user,
            )
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(self.request, "Documento adjuntado correctamente.")
        return super().form_valid(form)


class PostulacionEnviarView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Envia la postulacion a revision si se cumplen los requisitos (RF-05, RF-06)."""

    permission_required = "practicas.change_practica"
    form_class = ConfirmarForm
    titulo = "Enviar postulacion"
    descripcion = (
        "Se validaran el plazo, los dias de anticipacion, las horas minimas, "
        "el plan y los documentos firmados antes de enviar la postulacion."
    )
    texto_boton = "Enviar postulacion"

    def get_practica(self):
        if not hasattr(self, "_practica"):
            self._practica = _practica_propia_accion(
                self.request.user, self.kwargs["pk"]
            )
        return self._practica

    def get_cancel_url(self):
        return reverse("practicas:practica_detail")

    def get_success_url(self):
        return reverse("practicas:practica_detail")

    def form_valid(self, form):
        practica = self.get_practica()
        try:
            enviar_postulacion(
                practica, _usuario_envio(self.request.user, practica)
            )
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(self.request, "Postulacion enviada correctamente.")
        return super().form_valid(form)


class DocumentoDescargarView(
    PermissionRequiredMixin, LoginRequiredMixin, DetailView
):
    """Descarga un documento solo si la practica es visible por rol (RNF-02)."""

    permission_required = "practicas.view_documento"
    model = Documento
    http_method_names = ["get", "head", "options"]

    def get_queryset(self):
        practicas = _filtrar_practicas_por_rol(
            Practica.objects.all(), self.request.user
        )
        return Documento.objects.select_related("practica").filter(
            practica__in=practicas
        )

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        try:
            archivo = self.object.archivo.open("rb")
        except (FileNotFoundError, OSError, ValueError) as error:
            raise Http404("El archivo del documento no existe.") from error
        nombre = os.path.basename(self.object.archivo.name)
        return FileResponse(archivo, as_attachment=True, filename=nombre)


class BitacoraListView(
    PermissionRequiredMixin, LoginRequiredMixin, ListView
):
    """Lista las bitacoras semanales del estudiante (RF-13)."""

    permission_required = "practicas.add_practica"
    model = BitacoraSemana
    template_name = "practicas/bitacorasemana_list.html"

    def get_queryset(self):
        qs = BitacoraSemana.objects.select_related(
            "practica", "practica__empresa"
        ).order_by("practica_id", "semana")
        if _es_admin(self.request.user):
            return qs
        return qs.filter(practica__estudiante=self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["practica_actual"] = _practica_para_bitacora(self.request.user)
        return context


class BitacoraCreateView(
    PermissionRequiredMixin, LoginRequiredMixin, FormView
):
    """Registra la bitacora de una semana (RF-13)."""

    permission_required = "practicas.add_practica"
    form_class = BitacoraForm
    template_name = "practicas/bitacorasemana_form.html"

    def _cargar_practica(self):
        self.practica = _practica_para_bitacora(self.request.user)
        return self.practica

    def get(self, request, *args, **kwargs):
        if self._cargar_practica() is None:
            messages.error(
                request,
                "No tienes una practica autorizada o en desarrollo para registrar bitacora.",
            )
            return redirect("practicas:practica_detail")
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        if self._cargar_practica() is None:
            messages.error(
                request,
                "No tienes una practica autorizada o en desarrollo para registrar bitacora.",
            )
            return redirect("practicas:practica_detail")
        return super().post(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["practica"] = getattr(self, "practica", None)
        context["bitacora"] = None
        return context

    def get_success_url(self):
        return reverse("practicas:bitacora_list")

    def form_valid(self, form):
        try:
            guardar_bitacora(
                self.practica, form.cleaned_data, self.request.user
            )
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(self.request, "Bitacora semanal guardada correctamente.")
        return super().form_valid(form)


class BitacoraUpdateView(
    PermissionRequiredMixin, LoginRequiredMixin, FormView
):
    """Actualiza una bitacora semanal propia (RF-13)."""

    permission_required = "practicas.add_practica"
    form_class = BitacoraForm
    template_name = "practicas/bitacorasemana_form.html"

    def _cargar_bitacora(self):
        qs = BitacoraSemana.objects.select_related(
            "practica", "practica__empresa"
        )
        if not _es_admin(self.request.user):
            qs = qs.filter(practica__estudiante=self.request.user)
        self.bitacora = get_object_or_404(qs, pk=self.kwargs["pk"])
        self.practica = self.bitacora.practica
        return self.bitacora

    def get(self, request, *args, **kwargs):
        self._cargar_bitacora()
        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        self._cargar_bitacora()
        return super().post(request, *args, **kwargs)

    def get_initial(self):
        initial = super().get_initial()
        if getattr(self, "bitacora", None):
            initial.update(
                model_to_dict(
                    self.bitacora,
                    fields=[
                        "semana",
                        "fecha_inicio_semana",
                        "horas",
                        "actividades",
                        "herramientas",
                        "dificultades",
                        "soluciones",
                        "resultados",
                    ],
                )
            )
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["practica"] = getattr(self, "practica", None)
        context["bitacora"] = getattr(self, "bitacora", None)
        return context

    def get_success_url(self):
        return reverse("practicas:bitacora_list")

    def form_valid(self, form):
        try:
            guardar_bitacora(
                self.practica, form.cleaned_data, self.request.user
            )
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(self.request, "Bitacora semanal actualizada correctamente.")
        return super().form_valid(form)


class TerminoNotificarView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Notifica el termino de la practica en desarrollo (RF-14)."""

    permission_required = "practicas.change_practica"
    form_class = ConfirmarForm
    titulo = "Notificar termino de la practica"
    descripcion = (
        "Se verificara que la fecha de termino se haya cumplido y que la "
        "bitacora complete las horas minimas exigidas."
    )
    texto_boton = "Notificar termino"

    def get_practica(self):
        if not hasattr(self, "_practica"):
            self._practica = _practica_propia_accion(
                self.request.user, self.kwargs["pk"]
            )
        return self._practica

    def get_cancel_url(self):
        return reverse("practicas:practica_detail")

    def get_success_url(self):
        return reverse("practicas:practica_detail")

    def form_valid(self, form):
        practica = self.get_practica()
        try:
            notificar_termino(practica, self.request.user)
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(self.request, "Termino de la practica notificado.")
        return super().form_valid(form)


class InformeEntregarView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Entrega el informe en PDF con anexos opcionales (RF-18, RF-23)."""

    permission_required = "practicas.change_practica"
    form_class = InformeForm
    titulo = "Entregar informe de practica"
    descripcion = (
        "Adjunte el informe en PDF y, si corresponde, los anexos en PDF o ZIP. "
        "Cada archivo puede pesar hasta 10 MB."
    )
    texto_boton = "Entregar informe"

    def get_practica(self):
        if not hasattr(self, "_practica"):
            self._practica = _practica_propia_accion(
                self.request.user, self.kwargs["pk"]
            )
        return self._practica

    def get_cancel_url(self):
        return reverse("practicas:practica_detail")

    def get_success_url(self):
        return reverse("practicas:practica_detail")

    def form_valid(self, form):
        practica = self.get_practica()
        try:
            entregar_informe(
                practica,
                form.cleaned_data["archivo"],
                self.request.user,
                anexos=form.cleaned_data.get("anexos"),
            )
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(self.request, "Informe entregado correctamente.")
        return super().form_valid(form)


class PostulacionListView(
    PermissionRequiredMixin, LoginRequiredMixin, ListView
):
    """Lista postulaciones visibles por rol, con filtro por estado (RF-08, RF-09)."""

    model = Practica
    template_name = "practicas/postulacion_list.html"

    def has_permission(self):
        user = self.request.user
        return bool(
            user.is_authenticated
            and (
                user.has_perm("practicas.recibir_practica")
                or user.has_perm("practicas.resolver_practica")
            )
        )

    def get_queryset(self):
        qs = _filtrar_practicas_por_rol(
            _queryset_practicas(), self.request.user
        )
        estado = (self.request.GET.get("estado") or "").strip()
        if estado:
            qs = qs.filter(estado=estado)
        return qs.order_by("-pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["estados"] = Estado.choices
        context["estado_filtro"] = (self.request.GET.get("estado") or "").strip()
        return context


class PostulacionDetailView(
    PermissionRequiredMixin, LoginRequiredMixin, DetailView
):
    """Muestra datos, plan, documentos e historial de una postulacion."""

    model = Practica
    template_name = "practicas/postulacion_detail.html"

    def has_permission(self):
        user = self.request.user
        return bool(
            user.is_authenticated
            and (
                user.has_perm("practicas.recibir_practica")
                or user.has_perm("practicas.resolver_practica")
            )
        )

    def get_queryset(self):
        return _filtrar_practicas_por_rol(
            _queryset_practicas(), self.request.user
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(_contexto_detalle(self.object, self.request.user))
        return context


class PostulacionRecibirView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Registra la recepcion de una postulacion enviada (RF-08)."""

    permission_required = "practicas.recibir_practica"
    form_class = ConfirmarForm
    titulo = "Recibir postulacion"
    descripcion = (
        "Se registrara la recepcion y la practica pasara a revision, con un "
        "plazo de 5 dias habiles."
    )
    texto_boton = "Recibir postulacion"
    cancel_url_name = "practicas:postulacion_detail"

    def get_practica(self):
        if not hasattr(self, "_practica"):
            self._practica = _practica_visible(
                self.request.user, self.kwargs["pk"]
            )
        return self._practica

    def get_cancel_url_kwargs(self):
        return {"pk": self.get_practica().pk}

    def get_success_url(self):
        return reverse(
            "practicas:postulacion_detail",
            kwargs={"pk": self.get_practica().pk},
        )

    def form_valid(self, form):
        try:
            recibir_practica(self.get_practica(), self.request.user)
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(self.request, "Recepcion de postulacion registrada.")
        return super().form_valid(form)


class PostulacionResolverView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Aprobar, observar o rechazar una postulacion en revision (RF-09, RF-10)."""

    permission_required = "practicas.resolver_practica"
    form_class = ResolverForm
    titulo = "Resolver postulacion"
    descripcion = (
        "Seleccione la decision. Si opta por observar, es obligatorio explicar "
        "las observaciones para que el estudiante pueda corregir."
    )
    texto_boton = "Registrar decision"
    cancel_url_name = "practicas:postulacion_detail"

    def get_practica(self):
        if not hasattr(self, "_practica"):
            self._practica = _practica_visible(
                self.request.user, self.kwargs["pk"]
            )
        return self._practica

    def get_cancel_url_kwargs(self):
        return {"pk": self.get_practica().pk}

    def get_success_url(self):
        return reverse(
            "practicas:postulacion_detail",
            kwargs={"pk": self.get_practica().pk},
        )

    def form_valid(self, form):
        try:
            resolver_practica(
                self.get_practica(),
                form.cleaned_data["decision"],
                form.cleaned_data.get("comentario", ""),
                self.request.user,
            )
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(self.request, "Decision de revision registrada.")
        return super().form_valid(form)


class CartaEnviarView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Adjunta la Carta de Aceptacion y Compromiso (RF-11)."""

    permission_required = "practicas.recibir_practica"
    form_class = SubirPdfForm
    titulo = "Enviar carta de aceptacion y compromiso"
    descripcion = (
        "Adjunte la carta en PDF. El estudiante podra descargarla, firmarla "
        "con la empresa y subirla firmada."
    )
    texto_boton = "Enviar carta"
    cancel_url_name = "practicas:postulacion_detail"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["solo_archivo"] = True
        return kwargs

    def get_practica(self):
        if not hasattr(self, "_practica"):
            self._practica = _practica_visible(
                self.request.user, self.kwargs["pk"]
            )
        return self._practica

    def get_cancel_url_kwargs(self):
        return {"pk": self.get_practica().pk}

    def get_success_url(self):
        return reverse(
            "practicas:postulacion_detail",
            kwargs={"pk": self.get_practica().pk},
        )

    def form_valid(self, form):
        try:
            enviar_carta(
                self.get_practica(),
                form.cleaned_data["archivo"],
                self.request.user,
            )
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(self.request, "Carta enviada correctamente.")
        return super().form_valid(form)


class InicioAutorizarView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Autoriza el inicio de la practica con carta firmada (RF-12)."""

    permission_required = "practicas.recibir_practica"
    form_class = ConfirmarForm
    titulo = "Autorizar inicio de la practica"
    descripcion = (
        "Se verificara que la carta firmada haya sido recibida antes de la "
        "fecha de inicio y que hoy no supere esa fecha."
    )
    texto_boton = "Autorizar inicio"
    cancel_url_name = "practicas:postulacion_detail"

    def get_practica(self):
        if not hasattr(self, "_practica"):
            self._practica = _practica_visible(
                self.request.user, self.kwargs["pk"]
            )
        return self._practica

    def get_cancel_url_kwargs(self):
        return {"pk": self.get_practica().pk}

    def get_success_url(self):
        return reverse(
            "practicas:postulacion_detail",
            kwargs={"pk": self.get_practica().pk},
        )

    def form_valid(self, form):
        try:
            autorizar_inicio(self.get_practica(), self.request.user)
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(self.request, "Inicio de la practica autorizado.")
        return super().form_valid(form)


class CierreListView(
    PermissionRequiredMixin, LoginRequiredMixin, ListView
):
    """Lista practicas desde el termino notificado para gestionar el cierre."""

    permission_required = "practicas.gestionar_cierre"
    model = Practica
    template_name = "practicas/cierre_list.html"

    def get_queryset(self):
        qs = _filtrar_practicas_por_rol(
            _queryset_practicas(), self.request.user
        ).filter(estado__in=ESTADOS_CIERRE)
        return qs.annotate(
            supervisor_solicitado=Exists(
                EvaluacionSupervisor.objects.filter(practica=OuterRef("pk"))
            ),
            supervisor_respondido=Exists(
                EvaluacionSupervisor.objects.filter(
                    practica=OuterRef("pk"), respondida_en__isnull=False
                )
            ),
        ).order_by("-pk")


class PlazosProcesarView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Procesa plazos vencidos y envia recordatorios (RF-27)."""

    permission_required = "practicas.gestionar_cierre"
    form_class = ConfirmarForm
    titulo = "Procesar plazos"
    descripcion = (
        "Se cancelaran las correcciones vencidas, se reprobaran los informes "
        "con plazo vencido y se enviaran recordatorios de plazos proximos."
    )
    texto_boton = "Procesar plazos"
    cancel_url_name = "practicas:cierre_list"
    success_url = reverse_lazy("practicas:plazos_procesar")

    def form_valid(self, form):
        self.resultado = procesar_plazos()
        messages.success(
            self.request,
            "Plazos procesados: "
            f"{self.resultado['canceladas']} cancelada(s) y "
            f"{self.resultado['recordadas']} recordatorio(s).",
        )
        return self.render_to_response(self.get_context_data(form=form))


class ConstanciaEnviarView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Adjunta la constancia de termino para el estudiante (RF-15)."""

    permission_required = "practicas.gestionar_cierre"
    form_class = SubirPdfForm
    titulo = "Enviar constancia de termino"
    descripcion = (
        "Adjunte la constancia de termino en PDF. El estudiante debera subirla "
        "firmada por la empresa."
    )
    texto_boton = "Enviar constancia"
    cancel_url_name = "practicas:cierre_list"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["solo_archivo"] = True
        return kwargs

    def get_practica(self):
        if not hasattr(self, "_practica"):
            self._practica = _practica_visible(
                self.request.user, self.kwargs["pk"]
            )
        return self._practica

    def get_success_url(self):
        return reverse("practicas:cierre_list")

    def form_valid(self, form):
        try:
            enviar_constancia(
                self.get_practica(),
                form.cleaned_data["archivo"],
                self.request.user,
            )
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(self.request, "Constancia de termino enviada.")
        return super().form_valid(form)


class EncuestaRegistrarView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Marca la encuesta de percepcion como respondida (RF-15)."""

    permission_required = "practicas.gestionar_cierre"
    form_class = ConfirmarForm
    titulo = "Registrar encuesta de percepcion"
    descripcion = (
        "Se registrara que el estudiante respondio la encuesta de percepcion."
    )
    texto_boton = "Registrar encuesta"
    cancel_url_name = "practicas:cierre_list"

    def get_practica(self):
        if not hasattr(self, "_practica"):
            self._practica = _practica_visible(
                self.request.user, self.kwargs["pk"]
            )
        return self._practica

    def get_success_url(self):
        return reverse("practicas:cierre_list")

    def form_valid(self, form):
        try:
            registrar_encuesta(self.get_practica(), self.request.user)
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(self.request, "Encuesta registrada como respondida.")
        return super().form_valid(form)


class SupervisorSolicitarView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Solicita la evaluacion del supervisor con enlace unico (RF-16)."""

    permission_required = "practicas.gestionar_cierre"
    form_class = ConfirmarForm
    titulo = "Solicitar evaluacion del supervisor"
    descripcion = (
        "Se enviara al supervisor un correo con un enlace unico para responder "
        "la evaluacion de competencias."
    )
    texto_boton = "Solicitar evaluacion"
    cancel_url_name = "practicas:cierre_list"

    def get_practica(self):
        if not hasattr(self, "_practica"):
            self._practica = _practica_visible(
                self.request.user, self.kwargs["pk"]
            )
        return self._practica

    def get_success_url(self):
        return reverse("practicas:cierre_list")

    def form_valid(self, form):
        try:
            solicitar_evaluacion_supervisor(
                self.get_practica(), self.request.user
            )
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(
            self.request, "Solicitud de evaluacion enviada al supervisor."
        )
        return super().form_valid(form)


class RecepcionFormalizarView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Formaliza la recepcion del informe y revisa la habilitacion (RF-19)."""

    permission_required = "practicas.gestionar_cierre"
    form_class = ConfirmarForm
    titulo = "Formalizar recepcion del informe"
    descripcion = (
        "Se formalizara la recepcion del informe y se revisara la evaluacion "
        "del supervisor para habilitar la practica."
    )
    texto_boton = "Formalizar recepcion"
    cancel_url_name = "practicas:cierre_list"

    def get_practica(self):
        if not hasattr(self, "_practica"):
            self._practica = _practica_visible(
                self.request.user, self.kwargs["pk"]
            )
        return self._practica

    def get_success_url(self):
        return reverse("practicas:cierre_list")

    def form_valid(self, form):
        try:
            formalizar_recepcion(self.get_practica(), self.request.user)
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(self.request, "Recepcion del informe formalizada.")
        return super().form_valid(form)


class BannerRegistrarView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Registra en Banner una practica finalizada (RF-24)."""

    permission_required = "practicas.gestionar_cierre"
    form_class = ConfirmarForm
    titulo = "Registrar practica en Banner"
    descripcion = "Se marcara la practica finalizada como registrada en Banner."
    texto_boton = "Registrar en Banner"
    cancel_url_name = "practicas:cierre_list"

    def get_practica(self):
        if not hasattr(self, "_practica"):
            self._practica = _practica_visible(
                self.request.user, self.kwargs["pk"]
            )
        return self._practica

    def get_success_url(self):
        return reverse("practicas:cierre_list")

    def form_valid(self, form):
        try:
            registrar_banner(self.get_practica(), self.request.user)
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(self.request, "Practica registrada en Banner.")
        return super().form_valid(form)


class InformeListView(
    PermissionRequiredMixin, LoginRequiredMixin, ListView
):
    """Lista practicas habilitadas o en evaluacion para asignar docente (RF-21)."""

    permission_required = "practicas.asignar_docente"
    model = Practica
    template_name = "practicas/informe_list.html"

    def get_queryset(self):
        supervisor_ok = EvaluacionSupervisor.objects.filter(
            practica=OuterRef("pk"),
            respondida_en__isnull=False,
            nota__isnull=False,
            nota__gte=OuterRef("proceso__nota_minima"),
        )
        qs = _filtrar_practicas_por_rol(
            _queryset_practicas(), self.request.user
        ).filter(
            estado__in=ESTADOS_INFORME,
            recepcion_formalizada=True,
        )
        return (
            qs.filter(Exists(supervisor_ok))
            .annotate(
                supervisor_nota=Subquery(
                    EvaluacionSupervisor.objects.filter(
                        practica=OuterRef("pk")
                    ).values("nota")[:1]
                )
            )
            .order_by("-pk")
        )


class DocenteAsignarView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Asigna un docente evaluador y crea la evaluacion en borrador (RF-21)."""

    permission_required = "practicas.asignar_docente"
    form_class = AsignarDocenteForm
    titulo = "Asignar docente evaluador"
    descripcion = (
        "Seleccione un docente con permiso para evaluar informes. Se creara la "
        "evaluacion en borrador con los indicadores de la rubrica activa."
    )
    texto_boton = "Asignar docente"
    cancel_url_name = "practicas:informe_list"
    success_url = reverse_lazy("practicas:informe_list")

    def get_practica(self):
        if not hasattr(self, "_practica"):
            self._practica = _practica_visible(
                self.request.user, self.kwargs["pk"]
            )
        return self._practica

    def form_valid(self, form):
        practica = self.get_practica()
        try:
            asignar_docente(
                practica, form.cleaned_data["docente"], self.request.user
            )
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(self.request, "Docente evaluador asignado correctamente.")
        return super().form_valid(form)

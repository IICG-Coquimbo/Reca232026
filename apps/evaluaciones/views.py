"""Vistas de rubricas y evaluaciones de Practicas IICG.

Todas las vistas son basadas en clases genericas. Las acciones delegan en
apps/evaluaciones/servicios.py.
"""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import ValidationError
from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.generic import DetailView, FormView, ListView

from .forms import (
    ConfirmarForm,
    EvaluacionInformeForm,
    EvaluacionSupervisorForm,
    SubirRubricaForm,
)
from .models import EvaluacionInforme, EvaluacionSupervisor, Rubrica
from .servicios import (
    activar_rubrica,
    enviar_evaluacion,
    guardar_puntajes,
    importar_rubrica,
    responder_evaluacion_supervisor,
)


def _es_admin(user):
    """Indica si el usuario se trata como administrador para el flujo."""
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser or user.is_staff:
        return True
    return user.groups.filter(name="Administrador").exists()


def _agregar_errores_formulario(form, error):
    """Agrega los mensajes de un ValidationError al formulario."""
    mensajes = getattr(error, "messages", None) or [str(error)]
    for mensaje in mensajes:
        form.add_error(None, mensaje)


def _usuario_docente(user, evaluacion):
    """Permite al administrador actuar en nombre del docente asignado."""
    if _es_admin(user) and evaluacion.docente_id != user.pk:
        return evaluacion.docente
    return user


class _AccionMixin:
    """Contexto comun para las acciones de evaluaciones (FormView)."""

    template_name = "evaluaciones/accion_form.html"
    titulo = "Confirmar accion"
    descripcion = ""
    texto_boton = "Confirmar"
    cancel_url_name = None

    def get_cancel_url_kwargs(self):
        return {}

    def get_cancel_url(self):
        if not self.cancel_url_name:
            return ""
        return reverse(self.cancel_url_name, kwargs=self.get_cancel_url_kwargs())

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.setdefault("titulo", self.titulo)
        context.setdefault("descripcion", self.descripcion)
        context.setdefault("texto_boton", self.texto_boton)
        context.setdefault("cancel_url", self.get_cancel_url())
        context.setdefault("formulario_disponible", True)
        context.setdefault("enviada", False)
        return context


class RubricaListView(PermissionRequiredMixin, LoginRequiredMixin, ListView):
    """Lista las rubricas cargadas para gestionarlas (RF-20)."""

    permission_required = "practicas.gestionar_rubrica"
    model = Rubrica
    template_name = "evaluaciones/rubrica_list.html"

    def get_queryset(self):
        return (
            Rubrica.objects.select_related("creada_por")
            .annotate(
                total_secciones=Count("secciones", distinct=True),
                total_indicadores=Count(
                    "secciones__indicadores", distinct=True
                ),
            )
            .order_by("-activa", "-creada", "-pk")
        )


class RubricaDetailView(PermissionRequiredMixin, LoginRequiredMixin, DetailView):
    """Muestra secciones, indicadores y niveles de una rubrica."""

    permission_required = "evaluaciones.view_rubrica"
    model = Rubrica
    template_name = "evaluaciones/rubrica_detail.html"

    def get_queryset(self):
        return Rubrica.objects.select_related("creada_por").prefetch_related(
            "secciones__indicadores"
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        secciones = []
        for seccion in sorted(
            self.object.secciones.all(), key=lambda s: (s.orden, s.pk)
        ):
            indicadores = sorted(
                seccion.indicadores.all(),
                key=lambda indicador: (indicador.orden, indicador.pk),
            )
            secciones.append(
                {"seccion": seccion, "indicadores": indicadores}
            )
        context["secciones"] = secciones
        context["puede_gestionar"] = self.request.user.has_perm(
            "practicas.gestionar_rubrica"
        )
        return context


class RubricaSubirView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Importa una rubrica desde Excel (.xlsx) (RF-20)."""

    permission_required = "practicas.gestionar_rubrica"
    form_class = SubirRubricaForm
    titulo = "Subir rubrica"
    descripcion = (
        "Seleccione la rubrica en Excel (.xlsx, maximo 10 MB). Debe contener "
        "los niveles de 0, 1 y 2 puntos. La rubrica quedara inactiva hasta "
        "que se active."
    )
    texto_boton = "Importar rubrica"
    cancel_url_name = "evaluaciones:rubrica_list"

    def get_success_url(self):
        return reverse(
            "evaluaciones:rubrica_detail", kwargs={"pk": self.rubrica.pk}
        )

    def form_valid(self, form):
        try:
            self.rubrica, avisos = importar_rubrica(
                form.cleaned_data["archivo"], self.request.user
            )
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        for aviso in avisos or []:
            messages.warning(self.request, aviso)
        messages.success(self.request, "Rubrica importada correctamente.")
        return super().form_valid(form)


class RubricaActivarView(
    PermissionRequiredMixin, LoginRequiredMixin, _AccionMixin, FormView
):
    """Activa una rubrica y desactiva las demas (RF-20)."""

    permission_required = "practicas.gestionar_rubrica"
    form_class = ConfirmarForm
    titulo = "Activar rubrica"
    descripcion = (
        "Al activar esta rubrica se desactivaran las demas. Solo puede haber "
        "una rubrica activa a la vez."
    )
    texto_boton = "Activar rubrica"
    cancel_url_name = "evaluaciones:rubrica_detail"

    def get_rubrica(self):
        if not hasattr(self, "_rubrica"):
            self._rubrica = get_object_or_404(
                Rubrica, pk=self.kwargs["pk"]
            )
        return self._rubrica

    def get_cancel_url_kwargs(self):
        return {"pk": self.get_rubrica().pk}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["rubrica"] = self.get_rubrica()
        return context

    def get_success_url(self):
        return reverse(
            "evaluaciones:rubrica_detail",
            kwargs={"pk": self.get_rubrica().pk},
        )

    def form_valid(self, form):
        try:
            activar_rubrica(self.get_rubrica(), self.request.user)
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(self.request, "Rubrica activada correctamente.")
        return super().form_valid(form)


class EvaluacionListView(
    PermissionRequiredMixin, LoginRequiredMixin, ListView
):
    """Lista las evaluaciones de informe del docente (RF-22)."""

    permission_required = "practicas.evaluar_informe"
    model = EvaluacionInforme
    template_name = "evaluaciones/evaluacion_list.html"

    def get_queryset(self):
        qs = EvaluacionInforme.objects.select_related(
            "practica",
            "practica__estudiante",
            "practica__empresa",
            "practica__proceso",
            "rubrica",
            "docente",
        ).order_by("-creada", "-pk")
        if _es_admin(self.request.user):
            return qs
        return qs.filter(docente=self.request.user)


class EvaluacionInformeFormView(
    PermissionRequiredMixin, LoginRequiredMixin, FormView
):
    """Guarda puntajes o envia la evaluacion del informe (RF-22, RF-23)."""

    permission_required = "practicas.evaluar_informe"
    form_class = EvaluacionInformeForm
    template_name = "evaluaciones/evaluacion_form.html"

    def get_evaluacion(self):
        if not hasattr(self, "_evaluacion"):
            qs = EvaluacionInforme.objects.select_related(
                "practica",
                "practica__estudiante",
                "practica__empresa",
                "practica__proceso",
                "rubrica",
                "docente",
            ).prefetch_related("rubrica__secciones__indicadores", "puntajes")
            if not _es_admin(self.request.user):
                qs = qs.filter(docente=self.request.user)
            self._evaluacion = get_object_or_404(qs, pk=self.kwargs["pk"])
        return self._evaluacion

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = self.get_evaluacion()
        return kwargs

    def get_success_url(self):
        return reverse(
            "evaluaciones:evaluacion_form",
            kwargs={"pk": self.get_evaluacion().pk},
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        evaluacion = self.get_evaluacion()
        form = context["form"]
        secciones = []
        for seccion in sorted(
            evaluacion.rubrica.secciones.all(), key=lambda s: (s.orden, s.pk)
        ):
            indicadores = []
            for indicador in sorted(
                seccion.indicadores.all(),
                key=lambda i: (i.orden, i.pk),
            ):
                campo = form[f"puntaje_{indicador.pk}"]
                indicadores.append(
                    {"indicador": indicador, "campo": campo}
                )
            secciones.append(
                {"seccion": seccion, "indicadores": indicadores}
            )
        context.update(
            {
                "evaluacion": evaluacion,
                "practica": evaluacion.practica,
                "secciones_form": secciones,
                "puede_editar": (
                    evaluacion.estado == EvaluacionInforme.Estado.BORRADOR
                ),
            }
        )
        return context

    def _accion_solicitada(self):
        data = self.request.POST
        accion = (
            data.get("accion") or data.get("boton") or ""
        ).strip().lower()
        if accion in (
            "enviar",
            "enviar_evaluacion",
            "enviar-evaluacion",
        ):
            return "enviar"
        if "enviar_evaluacion" in data or "enviar" in data:
            return "enviar"
        return "guardar"

    def form_valid(self, form):
        evaluacion = self.get_evaluacion()
        usuario = _usuario_docente(self.request.user, evaluacion)
        enviar = self._accion_solicitada() == "enviar"
        try:
            guardar_puntajes(
                evaluacion,
                form.puntajes(),
                form.cleaned_data.get("observaciones") or "",
                usuario,
            )
            if enviar:
                evaluacion.refresh_from_db()
                enviar_evaluacion(evaluacion, usuario)
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        if enviar:
            messages.success(
                self.request, "Evaluacion del informe enviada correctamente."
            )
        else:
            messages.success(self.request, "Borrador guardado correctamente.")
        return super().form_valid(form)


class SupervisorEvaluarView(_AccionMixin, FormView):
    """Formulario publico de evaluacion del supervisor mediante token."""

    form_class = EvaluacionSupervisorForm
    titulo = "Evaluacion del supervisor"
    descripcion = (
        "Complete las ocho competencias con un valor de 1.0 a 7.0. La nota "
        "del supervisor corresponde al promedio de ellas."
    )
    texto_boton = "Enviar evaluacion"

    def get_evaluacion(self):
        if not hasattr(self, "_evaluacion"):
            self._evaluacion = get_object_or_404(
                EvaluacionSupervisor.objects.select_related(
                    "practica",
                    "practica__estudiante",
                    "practica__empresa",
                    "practica__supervisor",
                ),
                token=self.kwargs["token"],
            )
        return self._evaluacion

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = self.get_evaluacion()
        return kwargs

    def get_success_url(self):
        return (
            reverse(
                "evaluaciones:supervisor_evaluar",
                kwargs={"token": self.kwargs["token"]},
            )
            + "?enviada=1"
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        evaluacion = self.get_evaluacion()
        respondida = evaluacion.respondida_en is not None
        context["evaluacion"] = evaluacion
        context["practica"] = evaluacion.practica
        context["enviada"] = (
            respondida and self.request.GET.get("enviada") == "1"
        )
        context["formulario_disponible"] = not respondida or bool(
            context["form"].errors
        )
        return context

    def form_valid(self, form):
        try:
            responder_evaluacion_supervisor(
                self.kwargs["token"], form.cleaned_data
            )
        except ValidationError as error:
            _agregar_errores_formulario(form, error)
            return self.form_invalid(form)
        messages.success(
            self.request, "Evaluacion del supervisor registrada correctamente."
        )
        return super().form_valid(form)

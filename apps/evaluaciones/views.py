from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from django.urls import reverse, reverse_lazy
from django.views.generic import DetailView, FormView, ListView

from apps.practicas.forms import ConfirmarForm

from .forms import EvaluacionInformeForm, EvaluacionSupervisorForm, SubirRubricaForm
from .models import EvaluacionInforme, EvaluacionSupervisor, Rubrica
from .servicios import (
    activar_rubrica,
    enviar_evaluacion,
    guardar_puntajes,
    importar_rubrica,
    responder_evaluacion_supervisor,
)


def _agregar_errores_al_formulario(form, error):
    if isinstance(error, ValidationError):
        for mensaje in error.messages:
            form.add_error(None, mensaje)
    else:
        form.add_error(None, str(error))


class RubricaListView(PermissionRequiredMixin, LoginRequiredMixin, ListView):
    permission_required = "practicas.gestionar_rubrica"
    model = Rubrica
    template_name = "evaluaciones/rubrica_list.html"

    def get_queryset(self):
        return Rubrica.objects.select_related("creada_por").order_by("-creada")


class RubricaDetailView(PermissionRequiredMixin, LoginRequiredMixin, DetailView):
    permission_required = "evaluaciones.view_rubrica"
    model = Rubrica
    template_name = "evaluaciones/rubrica_detail.html"

    def get_queryset(self):
        return Rubrica.objects.select_related("creada_por").prefetch_related(
            "secciones__indicadores"
        )


class RubricaSubirView(PermissionRequiredMixin, LoginRequiredMixin, FormView):
    permission_required = "practicas.gestionar_rubrica"
    form_class = SubirRubricaForm
    template_name = "evaluaciones/accion_form.html"
    success_url = reverse_lazy("evaluaciones:rubrica_list")
    extra_context = {
        "titulo": "Subir rúbrica",
        "texto_boton": "Subir rúbrica",
        "url_cancelar": reverse_lazy("evaluaciones:rubrica_list"),
    }

    def form_valid(self, form):
        try:
            rubrica, avisos = importar_rubrica(
                form.cleaned_data["archivo"],
                self.request.user,
            )
        except ValidationError as error:
            _agregar_errores_al_formulario(form, error)
            return self.form_invalid(form)

        self.rubrica = rubrica
        messages.success(self.request, "Rúbrica importada correctamente.")
        for aviso in avisos or []:
            messages.warning(self.request, aviso)
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("evaluaciones:rubrica_detail", kwargs={"pk": self.rubrica.pk})


class RubricaActivarView(PermissionRequiredMixin, LoginRequiredMixin, FormView):
    permission_required = "practicas.gestionar_rubrica"
    form_class = ConfirmarForm
    template_name = "evaluaciones/accion_form.html"
    success_url = reverse_lazy("evaluaciones:rubrica_list")

    def get_rubrica(self):
        if not hasattr(self, "_rubrica"):
            self._rubrica = get_object_or_404(Rubrica, pk=self.kwargs["pk"])
        return self._rubrica

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        rubrica = self.get_rubrica()
        context["rubrica"] = rubrica
        context["titulo"] = "Activar rúbrica"
        context["mensaje"] = (
            f'¿Desea activar la rúbrica "{rubrica.nombre}"? '
            "Se desactivarán las demás rúbricas."
        )
        context["texto_boton"] = "Activar"
        context["url_cancelar"] = reverse("evaluaciones:rubrica_list")
        return context

    def form_valid(self, form):
        try:
            activar_rubrica(self.get_rubrica(), self.request.user)
        except ValidationError as error:
            _agregar_errores_al_formulario(form, error)
            return self.form_invalid(form)

        messages.success(self.request, "Rúbrica activada correctamente.")
        return super().form_valid(form)


class EvaluacionInformeListView(PermissionRequiredMixin, LoginRequiredMixin, ListView):
    permission_required = "practicas.evaluar_informe"
    model = EvaluacionInforme
    template_name = "evaluaciones/evaluacion_list.html"

    def get_queryset(self):
        queryset = EvaluacionInforme.objects.select_related(
            "practica",
            "practica__estudiante",
            "practica__empresa",
            "rubrica",
            "docente",
        )
        if not self.request.user.is_superuser:
            queryset = queryset.filter(docente=self.request.user)
        return queryset.order_by("-creada")


class EvaluacionInformeEvaluarView(PermissionRequiredMixin, LoginRequiredMixin, FormView):
    permission_required = "practicas.evaluar_informe"
    form_class = EvaluacionInformeForm
    template_name = "evaluaciones/evaluacion_form.html"

    def get_evaluacion(self):
        if not hasattr(self, "_evaluacion"):
            queryset = EvaluacionInforme.objects.select_related(
                "practica",
                "practica__estudiante",
                "practica__empresa",
                "rubrica",
                "docente",
            )
            if not self.request.user.is_superuser:
                queryset = queryset.filter(docente=self.request.user)
            self._evaluacion = get_object_or_404(queryset, pk=self.kwargs["pk"])
        return self._evaluacion

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["evaluacion"] = self.get_evaluacion()
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        evaluacion = self.get_evaluacion()
        context["evaluacion"] = evaluacion
        context["puede_editar"] = evaluacion.docente_id == self.request.user.id
        return context

    def form_valid(self, form):
        evaluacion = self.get_evaluacion()
        accion = (self.request.POST.get("accion") or "guardar").lower()
        try:
            guardar_puntajes(
                evaluacion,
                form.puntajes_para_guardar(),
                form.cleaned_data.get("observaciones") or "",
                self.request.user,
            )
            if accion == "enviar":
                enviar_evaluacion(evaluacion, self.request.user)
        except ValidationError as error:
            _agregar_errores_al_formulario(form, error)
            return self.form_invalid(form)

        if accion == "enviar":
            messages.success(self.request, "Evaluación enviada correctamente.")
        else:
            messages.success(self.request, "Borrador guardado correctamente.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse(
            "evaluaciones:evaluacion_form",
            kwargs={"pk": self.get_evaluacion().pk},
        )


class EvaluacionSupervisorResponderView(FormView):
    form_class = EvaluacionSupervisorForm
    template_name = "evaluaciones/accion_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.evaluacion_supervisor = get_object_or_404(
            EvaluacionSupervisor.objects.select_related(
                "practica",
                "practica__estudiante",
                "practica__empresa",
                "practica__supervisor",
            ),
            token=kwargs["token"],
        )
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        if self.evaluacion_supervisor.respondida_en is not None:
            return self.render_to_response(
                self.get_context_data(form=None, ya_respondida=True)
            )
        return super().get(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = self.evaluacion_supervisor
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        evaluacion = self.evaluacion_supervisor
        estudiante = (
            evaluacion.practica.estudiante.get_full_name()
            or evaluacion.practica.estudiante.username
        )
        context["evaluacion_supervisor"] = evaluacion
        context["titulo"] = "Evaluación del supervisor"
        context["mensaje"] = (
            f"Práctica de {estudiante} en {evaluacion.practica.empresa.nombre}. "
            "Responda cada competencia en la escala de 1,0 a 7,0."
        )
        context["texto_boton"] = "Enviar evaluación"
        context["ya_respondida"] = context.get(
            "ya_respondida",
            evaluacion.respondida_en is not None and self.request.method == "GET",
        )
        return context

    def form_valid(self, form):
        try:
            evaluacion = responder_evaluacion_supervisor(
                self.evaluacion_supervisor.token,
                form.cleaned_data,
            )
        except ValidationError as error:
            _agregar_errores_al_formulario(form, error)
            return self.form_invalid(form)

        self.evaluacion_supervisor = evaluacion
        messages.success(self.request, "Evaluación enviada correctamente.")
        return super().form_valid(form)

    def get_success_url(self):
        return reverse(
            "evaluaciones:supervisor_evaluar",
            kwargs={"token": self.kwargs["token"]},
        )

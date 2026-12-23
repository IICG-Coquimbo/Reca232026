from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse_lazy
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    FormView,
    ListView,
    UpdateView,
    View,
)

from apps.practicas.forms import (
    BitacoraForm,
    ConfirmarForm,
    InformeForm,
    ImportarWordForm,
    PracticaForm,
    SubirPdfForm,
)
from apps.organizaciones.forms import EmpresaForm
from apps.practicas.models import BitacoraSemana, Documento, Practica


class PracticaDetailView(LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    model = Practica
    template_name = "practicas/practica_detail.html"
    context_object_name = "practica"
    permission_required = "practicas.add_practica"

    def get_object(self, queryset=None):
        usuario = self.request.user
        if usuario.is_superuser:
            # Administrador: la URL /practica/ sin pk no aplica; redirige a listado
            # Por ahora devuelve la primera practica (solo para no romper)
            return Practica.objects.first()
        if usuario.has_perm("practicas.recibir_practica") or usuario.has_perm(
            "practicas.resolver_practica"
        ):
            # Secretaria / Jefatura: /practica/ no tiene sentido sin pk;
            # devuelve None y el template muestra mensaje
            return None
        if usuario.has_perm("practicas.evaluar_informe"):
            # Docente: /practica/ sin pk no aplica
            return None
        # Estudiante: solo las suyas
        obj = (
            Practica.objects.filter(estudiante=usuario)
            .select_related("empresa", "supervisor", "proceso", "docente")
            .prefetch_related("documentos", "historial", "bitacoras")
            .first()
        )
        return obj

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        practica = ctx.get("practica")
        if practica is not None:
            ctx["documentos"] = practica.documentos.all().order_by("-fecha")
            ctx["historial"] = practica.historial.all().order_by("-fecha")
            ctx["bitacoras"] = practica.bitacoras.all().order_by("semana")
            ctx["plan"] = getattr(practica, "plan", None)
        else:
            ctx["documentos"] = []
            ctx["historial"] = []
            ctx["bitacoras"] = []
            ctx["plan"] = None
        return ctx


class PracticaImportarFormularioView(
    LoginRequiredMixin, PermissionRequiredMixin, FormView
):
    form_class = ImportarWordForm
    template_name = "parciales/accion_form.html"
    permission_required = "practicas.add_practica"
    success_url = reverse_lazy("practicas:practica_editar")

    def form_valid(self, form):
        from apps.practicas import servicios

        archivo = form.cleaned_data["archivo"]
        try:
            practica, avisos = servicios.importar_formulario(
                self.request.user, archivo
            )
        except ValidationError as e:
            form.add_error(None, e.messages[0] if e.messages else str(e))
            return self.form_invalid(form)
        self.request.session["practica_importada_id"] = practica.pk
        self.request.session["importar_avisos"] = avisos or []
        return super().form_valid(form)

    def get_success_url(self):
        pk = self.request.session.get("practica_importada_id")
        if pk:
            return reverse_lazy("practicas:practica_editar", kwargs={"pk": pk})
        return reverse_lazy("practicas:practica_detail")


class PracticaEditarView(
    LoginRequiredMixin, PermissionRequiredMixin, SuccessMessageMixin, UpdateView
):
    model = Practica
    form_class = PracticaForm
    template_name = "practicas/practica_form.html"
    permission_required = "practicas.change_practica"
    success_message = "Práctica actualizada correctamente."

    def get_queryset(self):
        usuario = self.request.user
        qs = Practica.objects.all()
        if usuario.is_superuser:
            return qs
        if usuario.has_perm("practicas.recibir_practica") or usuario.has_perm(
            "practicas.resolver_practica"
        ):
            return qs.exclude(estado="borrador")
        if usuario.has_perm("practicas.evaluar_informe"):
            return qs.filter(docente=usuario)
        return qs.filter(estudiante=usuario)

    def get_success_url(self):
        return reverse_lazy("practicas:practica_detail")


class EmpresaEditarView(
    LoginRequiredMixin, PermissionRequiredMixin, SuccessMessageMixin, UpdateView
):
    model = Practica
    form_class = EmpresaForm
    template_name = "practicas/empresa_form.html"
    permission_required = "practicas.change_practica"
    success_message = "Empresa y supervisor actualizados correctamente."

    def get_object(self, queryset=None):
        practica = super().get_object(queryset)
        return practica.empresa

    def get_queryset(self):
        usuario = self.request.user
        qs = Practica.objects.all()
        if usuario.is_superuser:
            return qs
        if usuario.has_perm("practicas.recibir_practica") or usuario.has_perm(
            "practicas.resolver_practica"
        ):
            return qs.exclude(estado="borrador")
        if usuario.has_perm("practicas.evaluar_informe"):
            return qs.filter(docente=usuario)
        return qs.filter(estudiante=usuario)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = self.get_object().empresa
        return kwargs

    def get_success_url(self):
        return reverse_lazy("practicas:practica_detail")


class PracticaImportarPlanView(
    LoginRequiredMixin, PermissionRequiredMixin, FormView
):
    form_class = ImportarWordForm
    template_name = "parciales/accion_form.html"
    permission_required = "practicas.change_practica"

    def dispatch(self, request, *args, **kwargs):
        self.practica = get_object_or_404(Practica, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        from apps.practicas import servicios

        archivo = form.cleaned_data["archivo"]
        try:
            avisos = servicios.importar_plan(
                self.practica, archivo, self.request.user
            )
        except ValidationError as e:
            form.add_error(None, e.messages[0] if e.messages else str(e))
            return self.form_invalid(form)
        self.request.session["importar_plan_avisos"] = avisos or []
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("practicas:practica_detail", kwargs={"pk": self.practica.pk})


class DocumentoSubirView(
    LoginRequiredMixin, PermissionRequiredMixin, FormView
):
    form_class = SubirPdfForm
    template_name = "parciales/accion_form.html"
    permission_required = "practicas.change_practica"

    def dispatch(self, request, *args, **kwargs):
        self.practica = get_object_or_404(Practica, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        from apps.practicas import servicios

        tipo = form.cleaned_data["tipo"]
        archivo = form.cleaned_data["archivo"]
        try:
            servicios.adjuntar_documento(
                self.practica, tipo, archivo, self.request.user
            )
        except ValidationError as e:
            form.add_error(None, e.messages[0] if e.messages else str(e))
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("practicas:practica_detail", kwargs={"pk": self.practica.pk})


class PostulacionEnviarView(
    LoginRequiredMixin, PermissionRequiredMixin, FormView
):
    form_class = ConfirmarForm
    template_name = "parciales/accion_form.html"
    permission_required = "practicas.change_practica"

    def dispatch(self, request, *args, **kwargs):
        self.practica = get_object_or_404(Practica, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        from apps.practicas import servicios

        try:
            servicios.enviar_postulacion(self.practica, self.request.user)
        except ValidationError as e:
            form.add_error(None, e.messages[0] if e.messages else str(e))
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("practicas:practica_detail", kwargs={"pk": self.practica.pk})


class DocumentoDescargarView(LoginRequiredMixin, View):
    def get(self, request, pk):
        documento = get_object_or_404(Documento, pk=pk)
        practica = documento.practica
        usuario = request.user

        puede_ver = False
        if usuario.is_superuser:
            puede_ver = True
        elif usuario.has_perm("practicas.recibir_practica") or usuario.has_perm(
            "practicas.resolver_practica"
        ):
            puede_ver = practica.estado != "borrador"
        elif usuario.has_perm("practicas.evaluar_informe"):
            puede_ver = practica.docente_id == usuario.id
        else:
            puede_ver = practica.estudiante_id == usuario.id

        if not puede_ver:
            raise Http404("No tiene permiso para descargar este documento.")

        if not documento.archivo:
            raise Http404("El archivo no existe.")

        response = FileResponse(documento.archivo.open("rb"), as_attachment=True)
        response["Content-Disposition"] = f'attachment; filename="{documento.archivo.name}"'
        return response


class BitacoraListView(
    LoginRequiredMixin, PermissionRequiredMixin, ListView
):
    model = BitacoraSemana
    template_name = "practicas/bitacora_list.html"
    context_object_name = "bitacoras"
    permission_required = "practicas.add_practica"

    def get_queryset(self):
        usuario = self.request.user
        qs = BitacoraSemana.objects.select_related("practica").all()
        if usuario.is_superuser:
            return qs
        if usuario.has_perm("practicas.recibir_practica") or usuario.has_perm(
            "practicas.resolver_practica"
        ):
            return qs.filter(practica__estado__in=["enviada", "en_revision", "con_observaciones", "aprobada", "autorizada", "en_desarrollo", "termino_notificado", "informe_recibido", "en_evaluacion", "informe_pendiente", "reprobada", "finalizada"]).exclude(practica__estado="borrador")
        if usuario.has_perm("practicas.evaluar_informe"):
            return qs.filter(practica__docente=usuario)
        return qs.filter(practica__estudiante=usuario)


class BitacoraCreateView(
    LoginRequiredMixin, PermissionRequiredMixin, SuccessMessageMixin, CreateView
):
    model = BitacoraSemana
    form_class = BitacoraForm
    template_name = "practicas/bitacora_form.html"
    permission_required = "practicas.add_practica"
    success_message = "Bitácora guardada correctamente."

    def get_practica(self):
        usuario = self.request.user
        practica = (
            Practica.objects.filter(estudiante=usuario)
            .filter(estado__in=["autorizada", "en_desarrollo"])
            .first()
        )
        return practica

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = None
        return kwargs

    def form_valid(self, form):
        from apps.practicas import servicios

        practica = self.get_practica()
        if practica is None:
            form.add_error(
                None,
                "No tiene una práctica en estado autorizada o en desarrollo para registrar bitácora.",
            )
            return self.form_invalid(form)
        datos = form.cleaned_data
        try:
            servicios.guardar_bitacora(
                practica,
                {
                    "semana": datos["semana"],
                    "fecha_inicio_semana": datos["fecha_inicio_semana"],
                    "horas": datos["horas"],
                    "actividades": datos["actividades"],
                    "herramientas": datos.get("herramientas", ""),
                    "dificultades": datos.get("dificultades", ""),
                    "soluciones": datos.get("soluciones", ""),
                    "resultados": datos.get("resultados", ""),
                },
                self.request.user,
            )
        except ValidationError as e:
            form.add_error(None, e.messages[0] if e.messages else str(e))
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("practicas:bitacora_list")


class BitacoraUpdateView(
    LoginRequiredMixin, PermissionRequiredMixin, SuccessMessageMixin, UpdateView
):
    model = BitacoraSemana
    form_class = BitacoraForm
    template_name = "practicas/bitacora_form.html"
    permission_required = "practicas.change_practica"
    success_message = "Bitácora actualizada correctamente."

    def get_queryset(self):
        usuario = self.request.user
        qs = BitacoraSemana.objects.all()
        if usuario.is_superuser:
            return qs
        if usuario.has_perm("practicas.recibir_practica") or usuario.has_perm(
            "practicas.resolver_practica"
        ):
            return qs.exclude(practica__estado="borrador")
        if usuario.has_perm("practicas.evaluar_informe"):
            return qs.filter(practica__docente=usuario)
        return qs.filter(practica__estudiante=usuario)

    def get_success_url(self):
        return reverse_lazy("practicas:bitacora_list")


class TerminoNotificarView(
    LoginRequiredMixin, PermissionRequiredMixin, FormView
):
    form_class = ConfirmarForm
    template_name = "parciales/accion_form.html"
    permission_required = "practicas.change_practica"

    def dispatch(self, request, *args, **kwargs):
        self.practica = get_object_or_404(Practica, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        from apps.practicas import servicios

        try:
            servicios.notificar_termino(self.practica, self.request.user)
        except ValidationError as e:
            form.add_error(None, e.messages[0] if e.messages else str(e))
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("practicas:practica_detail", kwargs={"pk": self.practica.pk})


class InformeEntregarView(
    LoginRequiredMixin, PermissionRequiredMixin, FormView
):
    form_class = InformeForm
    template_name = "parciales/accion_form.html"
    permission_required = "practicas.change_practica"

    def dispatch(self, request, *args, **kwargs):
        self.practica = get_object_or_404(Practica, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        from apps.practicas import servicios

        archivo = form.cleaned_data["archivo"]
        anexos = form.cleaned_data.get("anexos")
        try:
            servicios.entregar_informe(
                self.practica, self.request.user, archivo, anexos=anexos
            )
        except ValidationError as e:
            form.add_error(None, e.messages[0] if e.messages else str(e))
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("practicas:practica_detail", kwargs={"pk": self.practica.pk})


def _filtrar_practicas_por_rol(usuario, queryset):
    """Filtra queryset de Practica según el rol del usuario (RNF-02)."""
    if usuario.is_superuser:
        return queryset
    if usuario.has_perm("practicas.recibir_practica") or usuario.has_perm(
        "practicas.resolver_practica"
    ):
        return queryset.exclude(estado="borrador")
    if usuario.has_perm("practicas.evaluar_informe"):
        return queryset.filter(docente=usuario)
    return queryset.filter(estudiante=usuario)


class PracticaListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    model = Practica
    template_name = "practicas/practica_list.html"
    context_object_name = "practicas"
    permission_required = "practicas.view_practica"

    def get_queryset(self):
        return _filtrar_practicas_por_rol(self.request.user, Practica.objects.all())


class PostulacionListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    model = Practica
    template_name = "practicas/postulacion_list.html"
    context_object_name = "practicas"
    permission_required = "practicas.recibir_practica"

    def get_queryset(self):
        return _filtrar_practicas_por_rol(
            self.request.user, Practica.objects.exclude(estado="borrador")
        )


class CierreListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    model = Practica
    template_name = "practicas/cierre_list.html"
    context_object_name = "practicas"
    permission_required = "practicas.gestionar_cierre"

    ESTADOS_CIERRE = [
        "termino_notificado",
        "informe_recibido",
        "en_evaluacion",
        "informe_pendiente",
        "reprobada",
        "finalizada",
    ]

    def get_queryset(self):
        return _filtrar_practicas_por_rol(
            self.request.user,
            Practica.objects.filter(estado__in=self.ESTADOS_CIERRE),
        )


class InformeListView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    model = Practica
    template_name = "practicas/informe_list.html"
    context_object_name = "practicas"
    permission_required = "practicas.asignar_docente"

    ESTADOS_INFORME = ["informe_recibido", "en_evaluacion"]

    def get_queryset(self):
        return _filtrar_practicas_por_rol(
            self.request.user,
            Practica.objects.filter(estado__in=self.ESTADOS_INFORME),
        )

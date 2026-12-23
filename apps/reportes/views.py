from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.views.generic import TemplateView

from apps.practicas.servicios import (
    carga_docentes,
    plazos_por_vencer,
    promedio_notas,
    resumen_por_etapa,
)


class ReportePanelView(PermissionRequiredMixin, LoginRequiredMixin, TemplateView):
    permission_required = "practicas.ver_reportes"
    template_name = "reportes/reporte_panel.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["resumen_por_etapa"] = resumen_por_etapa()
        context["plazos_por_vencer"] = plazos_por_vencer()
        context["carga_docentes"] = carga_docentes()
        context["promedio_notas"] = promedio_notas()
        return context

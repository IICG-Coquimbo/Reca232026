from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView


class HomeView(LoginRequiredMixin, TemplateView):
    template_name = "inicio/home.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        user = self.request.user

        modulos = []
        if user.has_perm("practicas.add_practica"):
            modulos.append({"nombre": "Mi practica", "url_name": "practicas:practica_list"})
            modulos.append({"nombre": "Bitacora", "url_name": "practicas:bitacora_list"})
        if user.has_perm("practicas.recibir_practica") or user.has_perm("practicas.resolver_practica"):
            modulos.append({"nombre": "Postulaciones", "url_name": "practicas:postulacion_list"})
        if user.has_perm("practicas.gestionar_cierre"):
            modulos.append({"nombre": "Cierre", "url_name": "practicas:cierre_list"})
        if user.has_perm("practicas.gestionar_rubrica"):
            modulos.append({"nombre": "Rubricas", "url_name": "evaluaciones:rubrica_list"})
        if user.has_perm("practicas.asignar_docente"):
            modulos.append({"nombre": "Informes", "url_name": "practicas:informe_list"})
        if user.has_perm("practicas.evaluar_informe"):
            modulos.append({"nombre": "Mis evaluaciones", "url_name": "evaluaciones:evaluacion_list"})
        if user.has_perm("practicas.ver_reportes"):
            modulos.append({"nombre": "Reportes", "url_name": "reportes:reportes"})
        if user.has_perm("notificaciones.view_notificacion"):
            modulos.append({"nombre": "Notificaciones", "url_name": "notificaciones:notificacion_list"})
        if user.is_staff:
            modulos.append({"nombre": "Administracion", "url_name": "admin:index"})

        grupos = [g.name for g in user.groups.all()]

        ctx["modulos"] = modulos
        ctx["rol"] = ", ".join(grupos) if grupos else "Sin grupo asignado"
        return ctx

from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import NoReverseMatch, reverse
from django.views.generic import TemplateView


MODULOS = (
    ("practicas:mi_practica", ("practicas.add_practica",)),
    ("practicas:bitacora", ("practicas.add_practica",)),
    (
        "practicas:postulaciones",
        ("practicas.recibir_practica", "practicas.resolver_practica"),
    ),
    ("practicas:cierre", ("practicas.gestionar_cierre",)),
    ("evaluaciones:rubricas", ("practicas.gestionar_rubrica",)),
    ("practicas:informes", ("practicas.asignar_docente",)),
    ("evaluaciones:mis_evaluaciones", ("practicas.evaluar_informe",)),
    ("reportes:panel", ("practicas.ver_reportes",)),
    ("notificaciones:lista", ("notificaciones.view_notificacion",)),
)


class HomeView(LoginRequiredMixin, TemplateView):
    """Portada: saludo con nombre y rol, y tarjetas de los modulos
    a los que el usuario tiene acceso segun sus permisos."""
    template_name = "inicio/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        grupo = user.groups.first()
        context["nombre_usuario"] = user.get_full_name() or user.username
        context["rol_usuario"] = grupo.name if grupo else "Sin rol asignado"
        context["hay_modulos"] = self._hay_modulos(user)
        return context

    @staticmethod
    def _hay_modulos(user):
        for nombre_url, permisos in MODULOS:
            if not any(user.has_perm(permiso) for permiso in permisos):
                continue
            try:
                reverse(nombre_url)
            except NoReverseMatch:
                continue
            return True
        return False

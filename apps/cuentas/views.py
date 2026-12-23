from django.contrib.auth import login
from django.contrib.auth.views import LoginView as AuthLoginView
from django.contrib.auth.views import LogoutView as AuthLogoutView
from django.contrib.messages.views import SuccessMessageMixin
from django.urls import reverse_lazy
from django.views.generic import CreateView

from apps.cuentas.forms import LoginForm, RegistroForm


class LoginView(AuthLoginView):
    authentication_form = LoginForm
    template_name = "cuentas/login.html"


class LogoutView(AuthLogoutView):
    pass


class RegistroView(SuccessMessageMixin, CreateView):
    form_class = RegistroForm
    template_name = "cuentas/registro.html"
    success_url = reverse_lazy("inicio")
    success_message = "Registro completado. Bienvenido."

    def form_valid(self, form):
        response = super().form_valid(form)
        login(self.request, self.object)
        return response

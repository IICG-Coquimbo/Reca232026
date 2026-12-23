from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse_lazy
from django.views.generic import FormView

from apps.cuentas.forms import RegistroForm
from apps.cuentas.models import PerfilUsuario

User = get_user_model()


class RegistroView(FormView):
    form_class = RegistroForm
    template_name = "cuentas/registro.html"
    success_url = reverse_lazy("cuentas:login")

    def form_valid(self, form):
        username = form.cleaned_data["username"]
        password = form.cleaned_data["password1"]
        rut = form.cleaned_data["rut"]
        user = User.objects.create_user(username=username, password=password)
        grupo, _ = Group.objects.get_or_create(name="Estudiante")
        user.groups.add(grupo)
        PerfilUsuario.objects.create(usuario=user, rut=rut)
        return super().form_valid(form)

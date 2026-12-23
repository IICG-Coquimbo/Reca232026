from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User

from apps.cuentas.models import PerfilUsuario


class LoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            campo.widget.attrs.update({"class": "form-control"})


class RegistroForm(forms.Form):
    username = forms.CharField(
        label="Correo",
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control"}),
        help_text="Se usará como nombre de usuario. Ejemplo: nombre@ucn.cl",
    )
    password1 = forms.CharField(
        label="Contraseña",
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )
    password2 = forms.CharField(
        label="Confirmar contraseña",
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )
    rut = forms.CharField(
        label="RUT",
        max_length=12,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )

    def clean_username(self):
        username = self.cleaned_data.get("username")
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError("Ya existe un usuario con ese correo.")
        return username

    def clean_rut(self):
        rut = self.cleaned_data.get("rut")
        if PerfilUsuario.objects.filter(rut=rut).exists():
            raise forms.ValidationError("Ya existe un perfil con ese RUT.")
        return rut

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("password1")
        p2 = cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Las contraseñas no coinciden.")
        return cleaned


class PerfilUsuarioForm(forms.ModelForm):
    class Meta:
        model = PerfilUsuario
        fields = ["rut", "telefono", "anio_ingreso", "nivel_estudios"]
        labels = {
            "rut": "RUT",
            "telefono": "Teléfono",
            "anio_ingreso": "Año de ingreso",
            "nivel_estudios": "Nivel de estudios",
        }
        widgets = {
            "rut": forms.TextInput(attrs={"class": "form-control"}),
            "telefono": forms.TextInput(attrs={"class": "form-control"}),
            "anio_ingreso": forms.NumberInput(attrs={"class": "form-control"}),
            "nivel_estudios": forms.TextInput(attrs={"class": "form-control"}),
        }

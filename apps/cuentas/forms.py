from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password

from apps.cuentas.models import PerfilUsuario

User = get_user_model()


class LoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Correo"
        self.fields["password"].label = "Contrasena"
        for campo in self.fields.values():
            campo.widget.attrs["class"] = "form-control"


class RegistroForm(forms.Form):
    correo = forms.EmailField(
        label="Correo",
        widget=forms.EmailInput(attrs={"class": "form-control"}),
    )
    password1 = forms.CharField(
        label="Contrasena",
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )
    password2 = forms.CharField(
        label="Confirmar contrasena",
        widget=forms.PasswordInput(attrs={"class": "form-control"}),
    )
    rut = forms.CharField(
        label="RUT",
        max_length=12,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    telefono = forms.CharField(
        label="Telefono",
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    anio_ingreso = forms.IntegerField(
        label="Anio de ingreso",
        required=False,
        min_value=1,
        widget=forms.NumberInput(attrs={"class": "form-control"}),
    )
    nivel_estudios = forms.CharField(
        label="Nivel de estudios",
        max_length=40,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )

    def clean_correo(self):
        correo = self.cleaned_data["correo"].strip().lower()
        if User.objects.filter(username=correo).exists():
            raise forms.ValidationError("Ya existe una cuenta con este correo.")
        return correo

    def clean(self):
        cleaned = super().clean()
        password1 = cleaned.get("password1")
        password2 = cleaned.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "Las contrasenas no coinciden.")
        if password1 and not password2:
            validate_password(password1)
        return cleaned

    def save(self):
        datos = self.cleaned_data
        usuario = User(username=datos["correo"], email=datos["correo"])
        usuario.set_password(datos["password1"])
        usuario.save()
        PerfilUsuario.objects.create(
            usuario=usuario,
            rut=datos["rut"],
            telefono=datos.get("telefono") or "",
            anio_ingreso=datos.get("anio_ingreso"),
            nivel_estudios=datos.get("nivel_estudios") or "",
        )
        grupo, _ = Group.objects.get_or_create(name="Estudiante")
        usuario.groups.add(grupo)
        return usuario

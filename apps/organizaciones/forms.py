from django import forms

from apps.organizaciones.models import Empresa, Supervisor


class EmpresaForm(forms.ModelForm):
    class Meta:
        model = Empresa
        fields = [
            "nombre",
            "rut",
            "direccion",
            "telefono",
            "actividad",
            "actividad_otra",
            "trabajadores",
            "ventas",
            "naturaleza",
        ]
        labels = {
            "nombre": "Nombre",
            "rut": "RUT",
            "direccion": "Dirección",
            "telefono": "Teléfono",
            "actividad": "Actividad",
            "actividad_otra": "Otra actividad",
            "trabajadores": "Tamaño por trabajadores",
            "ventas": "Ventas anuales",
            "naturaleza": "Naturaleza",
        }
        widgets = {
            "nombre": forms.TextInput(attrs={"class": "form-control"}),
            "rut": forms.TextInput(attrs={"class": "form-control"}),
            "direccion": forms.TextInput(attrs={"class": "form-control"}),
            "telefono": forms.TextInput(attrs={"class": "form-control"}),
            "actividad": forms.Select(attrs={"class": "form-select"}),
            "actividad_otra": forms.TextInput(attrs={"class": "form-control"}),
            "trabajadores": forms.Select(attrs={"class": "form-select"}),
            "ventas": forms.Select(attrs={"class": "form-select"}),
            "naturaleza": forms.Select(attrs={"class": "form-select"}),
        }

    def clean(self):
        cleaned = super().clean()
        actividad = cleaned.get("actividad")
        actividad_otra = cleaned.get("actividad_otra")
        if actividad == "otra" and not actividad_otra:
            self.add_error(
                "actividad_otra",
                "Debe especificar la actividad cuando se elige 'otra'.",
            )
        return cleaned


class SupervisorForm(forms.ModelForm):
    class Meta:
        model = Supervisor
        fields = ["empresa", "nombre", "cargo", "area", "correo", "telefono"]
        labels = {
            "empresa": "Empresa",
            "nombre": "Nombre",
            "cargo": "Cargo",
            "area": "Área",
            "correo": "Correo",
            "telefono": "Teléfono",
        }
        widgets = {
            "empresa": forms.Select(attrs={"class": "form-select"}),
            "nombre": forms.TextInput(attrs={"class": "form-control"}),
            "cargo": forms.TextInput(attrs={"class": "form-control"}),
            "area": forms.TextInput(attrs={"class": "form-control"}),
            "correo": forms.EmailInput(attrs={"class": "form-control"}),
            "telefono": forms.TextInput(attrs={"class": "form-control"}),
        }

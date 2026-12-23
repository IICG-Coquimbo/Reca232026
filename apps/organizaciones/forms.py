from django import forms

from .models import Empresa, Supervisor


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
            "direccion": "Dirección y ciudad",
            "telefono": "Teléfono",
            "actividad": "Actividad económica",
            "actividad_otra": "Otra actividad",
            "trabajadores": "Número de trabajadores",
            "ventas": "Tamaño por ventas anuales",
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
        cleaned_data = super().clean()
        actividad = cleaned_data.get("actividad")
        actividad_otra = (cleaned_data.get("actividad_otra") or "").strip()
        if actividad == Empresa.Actividad.OTRA and not actividad_otra:
            self.add_error(
                "actividad_otra",
                "Debe especificar la actividad cuando la opción es Otra.",
            )
        return cleaned_data


class SupervisorForm(forms.ModelForm):
    class Meta:
        model = Supervisor
        fields = ["nombre", "cargo", "area", "correo", "telefono"]
        labels = {
            "nombre": "Nombre",
            "cargo": "Cargo",
            "area": "Área o departamento",
            "correo": "Correo electrónico",
            "telefono": "Teléfono",
        }
        widgets = {
            "nombre": forms.TextInput(attrs={"class": "form-control"}),
            "cargo": forms.TextInput(attrs={"class": "form-control"}),
            "area": forms.TextInput(attrs={"class": "form-control"}),
            "correo": forms.EmailInput(attrs={"class": "form-control"}),
            "telefono": forms.TextInput(attrs={"class": "form-control"}),
        }

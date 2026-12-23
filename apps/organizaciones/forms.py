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
            "actividad": "Actividad económica",
            "actividad_otra": "Otra actividad",
            "trabajadores": "Tamaño por trabajadores",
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
        cleaned = super().clean()
        if cleaned.get("actividad") == Empresa.Actividad.OTRA and not cleaned.get("actividad_otra"):
            self.add_error(
                "actividad_otra",
                "Debe indicar la otra actividad cuando selecciona Otra.",
            )
        return cleaned


class SupervisorForm(forms.ModelForm):
    """Datos del supervisor de la practica (la empresa la fija la practica)."""

    class Meta:
        model = Supervisor
        fields = ["nombre", "cargo", "area", "correo", "telefono"]
        labels = {
            "nombre": "Nombre",
            "cargo": "Cargo",
            "area": "Área",
            "correo": "Correo",
            "telefono": "Teléfono",
        }
        widgets = {
            "nombre": forms.TextInput(attrs={"class": "form-control"}),
            "cargo": forms.TextInput(attrs={"class": "form-control"}),
            "area": forms.TextInput(attrs={"class": "form-control"}),
            "correo": forms.EmailInput(attrs={"class": "form-control"}),
            "telefono": forms.TextInput(attrs={"class": "form-control"}),
        }

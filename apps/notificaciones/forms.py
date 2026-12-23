from django import forms

from .models import Notificacion


class NotificacionForm(forms.ModelForm):
    class Meta:
        model = Notificacion
        fields = [
            "practica",
            "destinatario",
            "asunto",
            "cuerpo",
            "tipo",
            "enviada",
            "error",
        ]
        labels = {
            "practica": "Práctica",
            "destinatario": "Destinatario",
            "asunto": "Asunto",
            "cuerpo": "Cuerpo",
            "tipo": "Tipo",
            "enviada": "Enviada",
            "error": "Error",
        }
        widgets = {
            "practica": forms.Select(attrs={"class": "form-select"}),
            "destinatario": forms.EmailInput(attrs={"class": "form-control"}),
            "asunto": forms.TextInput(attrs={"class": "form-control"}),
            "cuerpo": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "tipo": forms.TextInput(attrs={"class": "form-control"}),
            "enviada": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "error": forms.TextInput(attrs={"class": "form-control"}),
        }

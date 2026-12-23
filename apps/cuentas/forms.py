from django import forms
from .models import PerfilUsuario


class PerfilUsuarioForm(forms.ModelForm):
    class Meta:
        model = PerfilUsuario
        fields = ['rut', 'telefono', 'anio_ingreso', 'nivel_estudios']
        widgets = {
            'rut': forms.TextInput(attrs={'maxlength': 12, 'placeholder': '12345678-9'}),
            'telefono': forms.TextInput(attrs={'maxlength': 20, 'placeholder': 'Teléfono opcional'}),
            'anio_ingreso': forms.NumberInput(attrs={'min': 1900, 'max': 2026}),
            'nivel_estudios': forms.TextInput(attrs={'placeholder': 'Ej. octavo nivel'}),
        }
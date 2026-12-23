from django import forms
from .models import Empresa, Supervisor


class EmpresaForm(forms.ModelForm):
    class Meta:
        model = Empresa
        fields = ['nombre', 'rut', 'direccion', 'telefono', 'actividad', 'actividad_otra', 'trabajadores', 'ventas', 'naturaleza']
        widgets = {
            'rut': forms.TextInput(attrs={'maxlength': 12, 'placeholder': '12345678-9'}),
            'direccion': forms.TextInput(attrs={'placeholder': 'Dirección y ciudad'}),
            'telefono': forms.TextInput(attrs={'maxlength': 20, 'placeholder': 'Teléfono opcional'}),
            'actividad': forms.Select(attrs={'class': 'form-select'}),
            'actividad_otra': forms.TextInput(attrs={'placeholder': 'Otra actividad', 'maxlength': 100}),
            'trabajadores': forms.Select(attrs={'class': 'form-select'}),
            'ventas': forms.Select(attrs={'class': 'form-select'}),
            'naturaleza': forms.Select(attrs={'class': 'form-select'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        actividad = cleaned_data.get('actividad')
        actividad_otra = cleaned_data.get('actividad_otra')
        if actividad == 'otra' and not actividad_otra:
            self.add_error('actividad_otra', 'Especifique la actividad')
        return cleaned_data


class SupervisorForm(forms.ModelForm):
    class Meta:
        model = Supervisor
        fields = ['empresa', 'nombre', 'cargo', 'area', 'correo', 'telefono']
        widgets = {
            'empresa': forms.Select(attrs={'class': 'form-select'}),
            'nombre': forms.TextInput(attrs={'placeholder': 'Nombre del supervisor'}),
            'cargo': forms.TextInput(attrs={'placeholder': 'Cargo'}),
            'area': forms.TextInput(attrs={'placeholder': 'Área', 'maxlength': 100}),
            'correo': forms.EmailInput(attrs={'placeholder': 'correo@ejemplo.com'}),
            'telefono': forms.TextInput(attrs={'maxlength': 20, 'placeholder': 'Teléfono opcional'}),
        }
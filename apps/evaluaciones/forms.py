from django import forms
from .models import Rubrica


class RubricaExcelUploadForm(forms.ModelForm):
    class Meta:
        model = Rubrica
        fields = ['nombre', 'carrera', 'archivo', 'exigencia', 'activa']
        widgets = {
            'nombre': forms.TextInput(attrs={'placeholder': 'Nombre de la rúbrica', 'maxlength': 200}),
            'carrera': forms.TextInput(attrs={'placeholder': 'Carrera (opcional)', 'maxlength': 150}),
            'archivo': forms.FileInput(attrs={
                'accept': '.xlsx',
                'class': 'form-control',
                'title': 'Subir archivo Excel de rúbrica .xlsx (máx. 10 MB)'
            }),
            'exigencia': forms.NumberInput(attrs={'step': '0.01', 'min': '0.00', 'max': '1.00', 'placeholder': '0.60'}),
            'activa': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def clean_archivo(self):
        archivo = self.cleaned_data.get('archivo')
        if archivo:
            max_size = 10 * 1024 * 1024  # 10 MB
            if archivo.size > max_size:
                raise forms.ValidationError(
                    'El archivo no puede superar los 10 MB. '
                    'Tamaño actual: %.2f MB' % (archivo.size / (1024 * 1024))
                )
            # Validate Excel file extension
            import os
            ext = os.path.splitext(archivo.name)[1].lower()
            if ext not in ['.xlsx']:
                raise forms.ValidationError(
                    'Formato no compatible. Solo se aceptan archivos .xlsx'
                )
        return archivo
from django import forms
from .models import (
    ProcesoAcademico,
    Practica,
    Documento,
    PlanPractica,
    ItemPlan,
    BitacoraSemana,
    HistorialEtapa,
)


class ProcesoAcademicoForm(forms.ModelForm):
    class Meta:
        model = ProcesoAcademico
        fields = [
            'nombre', 'fecha_limite_postulacion', 'fecha_cierre_registro',
            'horas_minimas', 'dias_habiles_anticipacion', 'nota_minima',
            'peso_informe', 'peso_supervisor', 'encuesta_desde', 'activo',
        ]
        widgets = {
            'fecha_limite_postulacion': forms.DateInput(attrs={'type': 'date'}),
            'fecha_cierre_registro': forms.DateInput(attrs={'type': 'date'}),
            'encuesta_desde': forms.DateInput(attrs={'type': 'date'}),
            'horas_minimas': forms.NumberInput(attrs={'min': 420}),
            'dias_habiles_anticipacion': forms.NumberInput(attrs={'min': 1}),
            'nota_minima': forms.NumberInput(attrs={'step': '0.1'}),
            'peso_informe': forms.NumberInput(attrs={'min': 0, 'max': 100}),
            'peso_supervisor': forms.NumberInput(attrs={'min': 0, 'max': 100}),
            'activo': forms.CheckboxInput(),
        }


class PracticaForm(forms.ModelForm):
    class Meta:
        model = Practica
        fields = [
            'estudiante', 'proceso', 'empresa', 'supervisor', 'docente',
            'como_consiguio', 'como_consiguio_otro', 'modalidad',
            'supervision_remota', 'plataforma',
            'fecha_inicio', 'fecha_termino', 'total_horas', 'dias_trabajo',
            'horario', 'colacion', 'estado',
        ]
        widgets = {
            'estudiante': forms.Select(attrs={'class': 'form-select'}),
            'proceso': forms.Select(attrs={'class': 'form-select'}),
            'empresa': forms.Select(attrs={'class': 'form-select'}),
            'supervisor': forms.Select(attrs={'class': 'form-select'}),
            'docente': forms.Select(attrs={'class': 'form-select'}),
            'como_consiguio': forms.Select(attrs={'class': 'form-select'}),
            'como_consiguio_otro': forms.TextInput(attrs={'placeholder': 'Opcional', 'maxlength': 100}),
            'modalidad': forms.Select(attrs={'class': 'form-select'}),
            'supervision_remota': forms.TextInput(attrs={'placeholder': 'Opcional', 'maxlength': 200}),
            'plataforma': forms.TextInput(attrs={'placeholder': 'Opcional', 'maxlength': 60}),
            'fecha_inicio': forms.DateInput(attrs={'type': 'date'}),
            'fecha_termino': forms.DateInput(attrs={'type': 'date'}),
            'total_horas': forms.NumberInput(attrs={'min': 0, 'step': 1}),
            'dias_trabajo': forms.TextInput(attrs={'placeholder': 'Opcional', 'maxlength': 80}),
            'horario': forms.TextInput(attrs={'placeholder': 'Opcional', 'maxlength': 120}),
            'colacion': forms.TextInput(attrs={'placeholder': 'Opcional', 'maxlength': 60}),
            'estado': forms.Select(attrs={'class': 'form-select'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        como_consiguio = cleaned_data.get('como_consiguio')
        como_consiguio_otro = cleaned_data.get('como_consiguio_otro')
        if como_consiguio == 'otro' and not como_consiguio_otro:
            self.add_error('como_consiguio_otro', 'Especifique cómo consiguió la práctica')
        return cleaned_data


class DocumentoForm(forms.ModelForm):
    class Meta:
        model = Documento
        fields = ['practica', 'tipo', 'archivo', 'version', 'subido_por']
        widgets = {
            'practica': forms.Select(attrs={'class': 'form-select'}),
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'version': forms.NumberInput(attrs={'min': 1, 'value': 1}),
            'subido_por': forms.Select(attrs={'class': 'form-select'}),
        }


class PlanPracticaForm(forms.ModelForm):
    class Meta:
        model = PlanPractica
        fields = ['practica', 'objetivo_general', 'software', 'fecha_inicio', 'fecha_termino', 'total_horas']
        widgets = {
            'practica': forms.HiddenInput(),
            'objetivo_general': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Objetivo general de la práctica'}),
            'software': forms.TextInput(attrs={'placeholder': 'Software usado (opcional)'}),
            'fecha_inicio': forms.DateInput(attrs={'type': 'date'}),
            'fecha_termino': forms.DateInput(attrs={'type': 'date'}),
            'total_horas': forms.NumberInput(attrs={'min': 0, 'step': 1}),
        }


class ItemPlanForm(forms.ModelForm):
    class Meta:
        model = ItemPlan
        fields = ['plan', 'tipo', 'codigo', 'texto']
        widgets = {
            'plan': forms.HiddenInput(),
            'tipo': forms.Select(attrs={'class': 'form-select'}),
            'codigo': forms.TextInput(attrs={'maxlength': 10, 'placeholder': 'Ej. OE1, 1, P1'}),
            'texto': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Descripción del ítem'}),
        }


class BitacoraSemanaForm(forms.ModelForm):
    class Meta:
        model = BitacoraSemana
        fields = ['practica', 'semana', 'fecha_inicio_semana', 'horas', 'actividades', 'herramientas', 'dificultades', 'soluciones', 'resultados']
        widgets = {
            'practica': forms.HiddenInput(),
            'semana': forms.NumberInput(attrs={'min': 1}),
            'fecha_inicio_semana': forms.DateInput(attrs={'type': 'date'}),
            'horas': forms.NumberInput(attrs={'min': 0}),
            'actividades': forms.Textarea(attrs={'rows': 3}),
            'herramientas': forms.TextInput(attrs={'placeholder': 'Opcional', 'maxlength': 200}),
            'dificultades': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Opcional'}),
            'soluciones': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Opcional'}),
            'resultados': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Opcional'}),
        }

    def clean(self):
        cleaned_data = super().clean()
        practica = cleaned_data.get('practica')
        semana = cleaned_data.get('semana')
        if practica and semana:
            if practica.bitacoras.filter(semana=semana).exists():
                self.add_error('semana', f'Ya existe una bitácora para la semana {semana}')


class HistorialEtapaForm(forms.ModelForm):
    class Meta:
        model = HistorialEtapa
        fields = ['practica', 'estado', 'comentario']
        widgets = {
            'practica': forms.HiddenInput(),
            'estado': forms.Select(attrs={'class': 'form-select'}),
            'comentario': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Opcional'}),
        }
from django import forms
from django.contrib.auth.models import Permission, User
from django.db.models import Q

from .models import BitacoraSemana, Documento, Practica


class PracticaForm(forms.ModelForm):
    class Meta:
        model = Practica
        fields = [
            "como_consiguio",
            "modalidad",
            "supervision_remota",
            "plataforma",
            "fecha_inicio",
            "fecha_termino",
            "total_horas",
            "horario",
        ]
        labels = {
            "como_consiguio": "Cómo consiguió la práctica",
            "modalidad": "Modalidad",
            "supervision_remota": "Supervisión remota",
            "plataforma": "Plataforma",
            "fecha_inicio": "Fecha de inicio",
            "fecha_termino": "Fecha de término",
            "total_horas": "Total de horas",
            "horario": "Horario",
        }
        widgets = {
            "como_consiguio": forms.Select(attrs={"class": "form-select"}),
            "modalidad": forms.Select(attrs={"class": "form-select"}),
            "supervision_remota": forms.TextInput(attrs={"class": "form-control"}),
            "plataforma": forms.TextInput(attrs={"class": "form-control"}),
            "fecha_inicio": forms.DateInput(format="%Y-%m-%d", attrs={"class": "form-control", "type": "date"}),
            "fecha_termino": forms.DateInput(format="%Y-%m-%d", attrs={"class": "form-control", "type": "date"}),
            "total_horas": forms.NumberInput(attrs={"class": "form-control"}),
            "horario": forms.TextInput(attrs={"class": "form-control"}),
        }


class BitacoraForm(forms.ModelForm):
    class Meta:
        model = BitacoraSemana
        fields = [
            "semana",
            "fecha_inicio_semana",
            "horas",
            "actividades",
            "herramientas",
            "dificultades",
            "soluciones",
            "resultados",
        ]
        labels = {
            "semana": "Semana",
            "fecha_inicio_semana": "Fecha de inicio de la semana",
            "horas": "Horas",
            "actividades": "Actividades",
            "herramientas": "Herramientas",
            "dificultades": "Dificultades",
            "soluciones": "Soluciones",
            "resultados": "Resultados",
        }
        widgets = {
            "semana": forms.NumberInput(attrs={"class": "form-control"}),
            "fecha_inicio_semana": forms.DateInput(format="%Y-%m-%d", attrs={"class": "form-control", "type": "date"}),
            "horas": forms.NumberInput(attrs={"class": "form-control"}),
            "actividades": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "herramientas": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "dificultades": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "soluciones": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "resultados": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }


class ImportarWordForm(forms.Form):
    archivo = forms.FileField(
        label="Archivo Word (.docx)",
        help_text="Formato .docx (Word), máximo 10 MB.",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )


class SubirPdfForm(forms.Form):
    TIPOS = [
        (Documento.Tipo.FORMULARIO_FIRMADO.value, Documento.Tipo.FORMULARIO_FIRMADO.label),
        (Documento.Tipo.PLAN_FIRMADO.value, Documento.Tipo.PLAN_FIRMADO.label),
        (Documento.Tipo.CARTA_FIRMADA.value, Documento.Tipo.CARTA_FIRMADA.label),
        (Documento.Tipo.CONSTANCIA_FIRMADA.value, Documento.Tipo.CONSTANCIA_FIRMADA.label),
    ]

    tipo = forms.ChoiceField(
        label="Tipo de documento",
        choices=TIPOS,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    archivo = forms.FileField(
        label="Archivo PDF",
        help_text="Formato .pdf, máximo 10 MB.",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )

    def __init__(self, *args, tipo_fijo=None, **kwargs):
        super().__init__(*args, **kwargs)
        if tipo_fijo:
            etiqueta = dict(self.TIPOS).get(tipo_fijo, tipo_fijo)
            self.fields["tipo"].choices = [(tipo_fijo, etiqueta)]
            self.fields["tipo"].initial = tipo_fijo
            self.fields["tipo"].widget = forms.HiddenInput()


class ConfirmarForm(forms.Form):
    pass


class ResolverForm(forms.Form):
    DECISIONES = [
        ("aprobada", "Aprobada"),
        ("con_observaciones", "Con observaciones"),
        ("rechazada", "Rechazada"),
    ]

    decision = forms.ChoiceField(
        label="Decisión",
        choices=DECISIONES,
        widget=forms.RadioSelect,
    )
    comentario = forms.CharField(
        label="Comentario",
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )

    def clean(self):
        cleaned_data = super().clean()
        decision = cleaned_data.get("decision")
        comentario = (cleaned_data.get("comentario") or "").strip()
        if decision == "con_observaciones" and not comentario:
            self.add_error("comentario", "Debe indicar un comentario cuando deja la postulación con observaciones.")
        return cleaned_data


class InformeForm(forms.Form):
    archivo = forms.FileField(
        label="Informe (PDF)",
        help_text="Solo PDF, máximo 10 MB.",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )
    anexos = forms.FileField(
        label="Anexos (opcional)",
        help_text="PDF o ZIP, máximo 10 MB.",
        required=False,
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )


class DocenteChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, docente):
        return docente.get_full_name() or docente.username


class AsignarDocenteForm(forms.Form):
    docente = DocenteChoiceField(
        label="Docente evaluador",
        queryset=User.objects.none(),
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        permiso = Permission.objects.filter(
            codename="evaluar_informe",
            content_type__app_label="practicas",
        ).first()
        docentes = User.objects.filter(is_active=True)
        if permiso:
            docentes = docentes.filter(
                Q(is_superuser=True) | Q(groups__permissions=permiso) | Q(user_permissions=permiso)
            ).distinct()
        else:
            docentes = docentes.filter(is_superuser=True)
        self.fields["docente"].queryset = docentes.order_by("first_name", "last_name", "username")

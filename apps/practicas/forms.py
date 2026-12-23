from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db.models import Q

from apps.practicas.models import BitacoraSemana, Practica


class PracticaForm(forms.ModelForm):
    class Meta:
        model = Practica
        fields = [
            "como_consiguio",
            "como_consiguio_otro",
            "modalidad",
            "supervision_remota",
            "plataforma",
            "fecha_inicio",
            "fecha_termino",
            "total_horas",
            "dias_trabajo",
            "horario",
            "colacion",
        ]
        labels = {
            "como_consiguio": "¿Cómo consiguió la práctica?",
            "como_consiguio_otro": "Otro medio",
            "modalidad": "Modalidad",
            "supervision_remota": "Supervisión remota",
            "plataforma": "Plataforma",
            "fecha_inicio": "Fecha de inicio",
            "fecha_termino": "Fecha de término",
            "total_horas": "Total de horas",
            "dias_trabajo": "Días de trabajo",
            "horario": "Horario",
            "colacion": "Colación",
        }
        widgets = {
            "como_consiguio": forms.Select(attrs={"class": "form-select"}),
            "como_consiguio_otro": forms.TextInput(attrs={"class": "form-control"}),
            "modalidad": forms.Select(attrs={"class": "form-select"}),
            "supervision_remota": forms.TextInput(attrs={"class": "form-control"}),
            "plataforma": forms.TextInput(attrs={"class": "form-control"}),
            "fecha_inicio": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"class": "form-control", "type": "date"},
            ),
            "fecha_termino": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"class": "form-control", "type": "date"},
            ),
            "total_horas": forms.NumberInput(attrs={"class": "form-control"}),
            "dias_trabajo": forms.TextInput(attrs={"class": "form-control"}),
            "horario": forms.TextInput(attrs={"class": "form-control"}),
            "colacion": forms.TextInput(attrs={"class": "form-control"}),
        }

    def clean(self):
        cleaned = super().clean()
        fecha_inicio = cleaned.get("fecha_inicio")
        fecha_termino = cleaned.get("fecha_termino")
        total_horas = cleaned.get("total_horas")
        if fecha_inicio and fecha_termino and fecha_termino < fecha_inicio:
            self.add_error(
                "fecha_termino",
                "La fecha de término no puede ser anterior a la fecha de inicio.",
            )
        return cleaned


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
            "fecha_inicio_semana": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"class": "form-control", "type": "date"},
            ),
            "horas": forms.NumberInput(attrs={"class": "form-control"}),
            "actividades": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "herramientas": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "dificultades": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "soluciones": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "resultados": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def clean(self):
        cleaned = super().clean()
        horas = cleaned.get("horas")
        if horas is not None and (horas < 1 or horas > 60):
            self.add_error("horas", "Las horas deben estar entre 1 y 60.")
        return cleaned


class ImportarWordForm(forms.Form):
    archivo = forms.FileField(
        label="Archivo Word",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
        help_text="Formato aceptado: .docx",
    )


class SubirPdfForm(forms.Form):
    TIPO_DOCUMENTO = [
        ("formulario_firmado", "Formulario firmado"),
        ("plan_firmado", "Plan firmado"),
        ("carta_firmada", "Carta firmada"),
        ("constancia_firmada", "Constancia firmada"),
    ]
    tipo = forms.ChoiceField(
        label="Tipo de documento",
        choices=TIPO_DOCUMENTO,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    archivo = forms.FileField(
        label="Archivo PDF",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
        help_text="Formato aceptado: .pdf",
    )


class ConfirmarForm(forms.Form):
    pass


class ResolverForm(forms.Form):
    DECISIONES = [
        ("aprobada", "Aprobar"),
        ("con_observaciones", "Con observaciones"),
        ("rechazada", "Rechazar"),
    ]
    decision = forms.ChoiceField(
        label="Decisión",
        choices=DECISIONES,
        widget=forms.RadioSelect,
    )
    comentario = forms.CharField(
        label="Comentario",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        required=False,
    )

    def clean(self):
        cleaned = super().clean()
        decision = cleaned.get("decision")
        comentario = cleaned.get("comentario")
        if decision == "con_observaciones" and not comentario:
            self.add_error(
                "comentario",
                "Debe escribir un comentario cuando la decisión es 'con observaciones'.",
            )
        return cleaned


class InformeForm(forms.Form):
    archivo = forms.FileField(
        label="Informe (PDF)",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
        help_text="Formato aceptado: .pdf",
    )
    anexos = forms.FileField(
        label="Anexos",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
        required=False,
        help_text="Opcional. Formato aceptado: .pdf o .zip",
    )


class EvaluacionSupervisorForm(forms.Form):
    COMPETENCIAS = [
        ("comunicacion", "Comunicación"),
        ("trabajo_equipo", "Trabajo en equipo"),
        ("responsabilidad", "Responsabilidad"),
        ("etica", "Ética"),
        ("resolucion_problemas", "Resolución de problemas"),
        ("aprendizaje", "Aprendizaje"),
        ("herramientas", "Herramientas"),
        ("orientacion_logro", "Orientación al logro"),
    ]
    for nombre, etiqueta in COMPETENCIAS:
        locals()[nombre] = forms.DecimalField(
            label=etiqueta,
            min_value=1.0,
            max_value=7.0,
            decimal_places=1,
            widget=forms.NumberInput(attrs={"class": "form-control"}),
            required=False,
        )
    del nombre, etiqueta

    horas_confirmadas = forms.BooleanField(
        label="¿Horas confirmadas?",
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
    comentarios = forms.CharField(
        label="Comentarios",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        required=False,
    )


class AsignarDocenteForm(forms.Form):
    docente = forms.ModelChoiceField(
        label="Docente",
        queryset=None,
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        User = get_user_model()
        try:
            permiso = Permission.objects.get(
                codename="evaluar_informe",
                content_type__app_label="practicas",
            )
        except Permission.DoesNotExist:
            permiso = None
        if permiso is not None:
            self.fields["docente"].queryset = User.objects.filter(
                Q(user_permissions=permiso)
                | Q(groups__permissions=permiso)
                | Q(is_superuser=True),
                is_active=True,
            ).distinct()
        else:
            self.fields["docente"].queryset = User.objects.none()

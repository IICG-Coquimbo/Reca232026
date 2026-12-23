from django import forms
from django.contrib.auth.models import Permission, User
from django.db.models import Q

from .models import BitacoraSemana, Documento, Practica, ProcesoAcademico

TIPOS_PDF = [
    (Documento.Tipo.FORMULARIO_FIRMADO.value, "Formulario firmado (PDF)"),
    (Documento.Tipo.PLAN_FIRMADO.value, "Plan firmado (PDF)"),
    (Documento.Tipo.CARTA_FIRMADA.value, "Carta firmada (PDF)"),
    (Documento.Tipo.CONSTANCIA_FIRMADA.value, "Constancia firmada (PDF)"),
]


class ProcesoAcademicoForm(forms.ModelForm):
    class Meta:
        model = ProcesoAcademico
        fields = [
            "nombre",
            "fecha_limite_postulacion",
            "fecha_cierre_registro",
            "horas_minimas",
            "dias_habiles_anticipacion",
            "nota_minima",
            "peso_informe",
            "peso_supervisor",
            "encuesta_desde",
            "activo",
        ]
        labels = {
            "nombre": "Nombre",
            "fecha_limite_postulacion": "Fecha límite de postulación",
            "fecha_cierre_registro": "Fecha de cierre de registro",
            "horas_minimas": "Horas mínimas",
            "dias_habiles_anticipacion": "Días hábiles de anticipación",
            "nota_minima": "Nota mínima",
            "peso_informe": "Peso del informe",
            "peso_supervisor": "Peso del supervisor",
            "encuesta_desde": "Encuesta obligatoria desde",
            "activo": "Activo",
        }
        widgets = {
            "nombre": forms.TextInput(attrs={"class": "form-control"}),
            "fecha_limite_postulacion": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"class": "form-control", "type": "date"},
            ),
            "fecha_cierre_registro": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"class": "form-control", "type": "date"},
            ),
            "horas_minimas": forms.NumberInput(attrs={"class": "form-control"}),
            "dias_habiles_anticipacion": forms.NumberInput(attrs={"class": "form-control"}),
            "nota_minima": forms.NumberInput(attrs={"class": "form-control"}),
            "peso_informe": forms.NumberInput(attrs={"class": "form-control"}),
            "peso_supervisor": forms.NumberInput(attrs={"class": "form-control"}),
            "encuesta_desde": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"class": "form-control", "type": "date"},
            ),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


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
            "como_consiguio_otro": "Especifique cómo la consiguió",
            "modalidad": "Modalidad",
            "supervision_remota": "Modalidad de supervisión remota",
            "plataforma": "Plataforma de conexión",
            "fecha_inicio": "Fecha de inicio",
            "fecha_termino": "Fecha de término",
            "total_horas": "Total de horas",
            "dias_trabajo": "Días de trabajo",
            "horario": "Horario de trabajo",
            "colacion": "Tiempo de colación",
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
        cleaned_data = super().clean()
        como_consiguio = cleaned_data.get("como_consiguio")
        como_consiguio_otro = (cleaned_data.get("como_consiguio_otro") or "").strip()
        if como_consiguio == Practica.ComoConsiguio.OTRO and not como_consiguio_otro:
            self.add_error(
                "como_consiguio_otro",
                "Debe especificar cómo consiguió la práctica.",
            )
        fecha_inicio = cleaned_data.get("fecha_inicio")
        fecha_termino = cleaned_data.get("fecha_termino")
        if fecha_inicio and fecha_termino and fecha_termino <= fecha_inicio:
            self.add_error(
                "fecha_termino",
                "La fecha de término debe ser posterior a la fecha de inicio.",
            )
        return cleaned_data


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

    def clean_semana(self):
        semana = self.cleaned_data["semana"]
        if semana <= 0:
            raise forms.ValidationError("La semana debe ser mayor que 0.")
        return semana

    def clean_horas(self):
        horas = self.cleaned_data["horas"]
        if horas < 1 or horas > 60:
            raise forms.ValidationError("Las horas deben estar entre 1 y 60.")
        return horas


class ImportarWordForm(forms.Form):
    archivo = forms.FileField(
        label="Archivo Word",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
        help_text="Formato aceptado: .docx (máximo 10 MB).",
    )


class SubirPdfForm(forms.Form):
    tipo = forms.ChoiceField(
        label="Tipo de documento",
        choices=TIPOS_PDF,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    archivo = forms.FileField(
        label="Documento PDF",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
        help_text="Formato aceptado: PDF (máximo 10 MB).",
    )

    def __init__(self, *args, solo_archivo=False, **kwargs):
        super().__init__(*args, **kwargs)
        if solo_archivo:
            self.fields.pop("tipo")


class ConfirmarForm(forms.Form):
    pass


class InformeForm(forms.Form):
    archivo = forms.FileField(
        label="Informe de práctica",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
        help_text="Formato aceptado: PDF (máximo 10 MB).",
    )
    anexos = forms.FileField(
        label="Anexos",
        required=False,
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
        help_text="Formato aceptado: .pdf o .zip (máximo 10 MB).",
    )


class ResolverForm(forms.Form):
    DECISIONES = [
        ("aprobada", "Aprobar"),
        ("con_observaciones", "Observar"),
        ("rechazada", "Rechazar"),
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
            self.add_error(
                "comentario",
                "Debe explicar las observaciones para esta decisión.",
            )
        return cleaned_data


class AsignarDocenteForm(forms.ModelForm):
    class Meta:
        model = Practica
        fields = ["docente"]
        labels = {"docente": "Docente evaluador"}
        widgets = {"docente": forms.Select(attrs={"class": "form-select"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["docente"].required = True
        permiso = Permission.objects.filter(
            content_type__app_label="practicas",
            codename="evaluar_informe",
        ).first()
        usuarios = User.objects.filter(is_active=True)
        if permiso:
            usuarios = usuarios.filter(
                Q(is_superuser=True)
                | Q(groups__permissions=permiso)
                | Q(user_permissions=permiso)
            ).distinct()
        else:
            usuarios = usuarios.filter(is_superuser=True)
        self.fields["docente"].queryset = usuarios.order_by("username")

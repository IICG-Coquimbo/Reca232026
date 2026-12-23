"""Formularios de la app practicas.

Los formularios de accion (ImportarWordForm, SubirPdfForm, ConfirmarForm,
ResolverForm, InformeForm, AsignarDocenteForm) no ejecutan logica de
negocio: la vista llama a la funcion de apps/practicas/servicios.py
desde form_valid con form.cleaned_data y muestra el ValidationError en
el formulario.
"""

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q

from apps.practicas.models import BitacoraSemana, Practica

User = get_user_model()

TIPOS_DOCUMENTO_FIRMADO = [
    ("formulario_firmado", "Formulario firmado (PDF)"),
    ("plan_firmado", "Plan firmado (PDF)"),
    ("carta_firmada", "Carta firmada por la empresa (PDF)"),
    ("constancia_firmada", "Constancia firmada (PDF)"),
]


class PracticaForm(forms.ModelForm):
    class Meta:
        model = Practica
        fields = [
            "modalidad",
            "fecha_inicio",
            "fecha_termino",
            "total_horas",
            "dias_trabajo",
            "horario",
            "colacion",
            "supervision_remota",
            "plataforma",
            "como_consiguio",
            "como_consiguio_otro",
        ]
        labels = {
            "modalidad": "Modalidad",
            "fecha_inicio": "Fecha de inicio",
            "fecha_termino": "Fecha de término",
            "total_horas": "Total de horas",
            "dias_trabajo": "Días de trabajo",
            "horario": "Horario",
            "colacion": "Tiempo de colación",
            "supervision_remota": "Supervisión remota",
            "plataforma": "Plataforma",
            "como_consiguio": "¿Cómo consiguió la práctica?",
            "como_consiguio_otro": "Otro medio",
        }
        widgets = {
            "modalidad": forms.Select(attrs={"class": "form-select"}),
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
            "supervision_remota": forms.TextInput(attrs={"class": "form-control"}),
            "plataforma": forms.TextInput(attrs={"class": "form-control"}),
            "como_consiguio": forms.Select(attrs={"class": "form-select"}),
            "como_consiguio_otro": forms.TextInput(attrs={"class": "form-control"}),
        }

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("como_consiguio") == Practica.ComoConsiguio.OTRO and not cleaned.get(
            "como_consiguio_otro"
        ):
            self.add_error(
                "como_consiguio_otro",
                "Debe indicar cómo consiguió la práctica cuando selecciona Otro.",
            )
        return cleaned


class BitacoraForm(forms.ModelForm):
    """Formulario de BitacoraSemana; la practica la asigna la vista."""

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
            "semana": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "fecha_inicio_semana": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"class": "form-control", "type": "date"},
            ),
            "horas": forms.NumberInput(
                attrs={"class": "form-control", "min": 1, "max": 60}
            ),
            "actividades": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "herramientas": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "dificultades": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "soluciones": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "resultados": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["semana"].min_value = 1
        self.fields["horas"].min_value = 1
        self.fields["horas"].max_value = 60


class ImportarWordForm(forms.Form):
    archivo = forms.FileField(
        label="Archivo Word",
        help_text="Formato aceptado: Word (.docx), máximo 10 MB.",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )


class SubirPdfForm(forms.Form):
    """Subida de un PDF firmado.

    Por defecto muestra el campo tipo con los cuatro documentos firmados
    (documento_subir). Si la vista conoce el tipo (carta o constancia),
    construye el formulario con SubirPdfForm(..., tipo="carta") y solo
    queda el campo archivo; el tipo fijo queda en form.tipo_fijo.
    """

    tipo = forms.ChoiceField(
        label="Tipo de documento",
        choices=TIPOS_DOCUMENTO_FIRMADO,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    archivo = forms.FileField(
        label="Archivo PDF",
        help_text="Formato aceptado: PDF, máximo 10 MB.",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )

    def __init__(self, *args, tipo=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.tipo_fijo = tipo
        if tipo is not None:
            self.fields.pop("tipo", None)


class ConfirmarForm(forms.Form):
    pass


class InformeForm(forms.Form):
    archivo = forms.FileField(
        label="Informe de práctica (PDF)",
        help_text="Formato aceptado: PDF, máximo 10 MB.",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )
    anexos = forms.FileField(
        label="Anexos",
        required=False,
        help_text="Opcional. Formato aceptado: PDF o ZIP, máximo 10 MB.",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )


class ResolverForm(forms.Form):
    DECISIONES = [
        ("aprobada", "Aprobar"),
        ("con_observaciones", "Aprobar con observaciones"),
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
        cleaned = super().clean()
        if cleaned.get("decision") == "con_observaciones" and not cleaned.get("comentario"):
            self.add_error(
                "comentario",
                "Debe indicar un comentario cuando la decisión es con observaciones.",
            )
        return cleaned


class AsignarDocenteForm(forms.Form):
    docente = forms.ModelChoiceField(
        queryset=User.objects.none(),
        label="Docente",
        empty_label="Seleccione un docente",
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["docente"].queryset = (
            User.objects.filter(is_active=True)
            .filter(
                Q(is_superuser=True)
                | Q(
                    groups__permissions__codename="evaluar_informe",
                    groups__permissions__content_type__app_label="practicas",
                )
                | Q(
                    user_permissions__codename="evaluar_informe",
                    user_permissions__content_type__app_label="practicas",
                )
            )
            .distinct()
            .order_by("first_name", "last_name", "username")
        )
        self.fields["docente"].label_from_instance = (
            lambda usuario: usuario.get_full_name() or usuario.username
        )

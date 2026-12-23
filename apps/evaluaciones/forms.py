from decimal import Decimal

from django import forms

from .models import EvaluacionInforme, EvaluacionSupervisor

COMPETENCIAS = [
    "comunicacion",
    "trabajo_equipo",
    "responsabilidad",
    "etica",
    "resolucion_problemas",
    "aprendizaje",
    "herramientas",
    "orientacion_logro",
]


class ConfirmarForm(forms.Form):
    pass


class SubirRubricaForm(forms.Form):
    archivo = forms.FileField(
        label="Rúbrica en Excel",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
        help_text="Formato aceptado: .xlsx (máximo 10 MB).",
    )


class EvaluacionSupervisorForm(forms.ModelForm):
    class Meta:
        model = EvaluacionSupervisor
        fields = ["horas_confirmadas"] + COMPETENCIAS + ["comentarios"]
        labels = {
            "horas_confirmadas": "Horas confirmadas",
            "comunicacion": "Comunicación",
            "trabajo_equipo": "Trabajo en equipo",
            "responsabilidad": "Responsabilidad",
            "etica": "Ética",
            "resolucion_problemas": "Resolución de problemas",
            "aprendizaje": "Aprendizaje",
            "herramientas": "Uso de herramientas",
            "orientacion_logro": "Orientación al logro",
            "comentarios": "Comentarios",
        }
        widgets = {
            "horas_confirmadas": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "comunicacion": forms.NumberInput(attrs={"class": "form-control"}),
            "trabajo_equipo": forms.NumberInput(attrs={"class": "form-control"}),
            "responsabilidad": forms.NumberInput(attrs={"class": "form-control"}),
            "etica": forms.NumberInput(attrs={"class": "form-control"}),
            "resolucion_problemas": forms.NumberInput(attrs={"class": "form-control"}),
            "aprendizaje": forms.NumberInput(attrs={"class": "form-control"}),
            "herramientas": forms.NumberInput(attrs={"class": "form-control"}),
            "orientacion_logro": forms.NumberInput(attrs={"class": "form-control"}),
            "comentarios": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nombre in COMPETENCIAS:
            self.fields[nombre].required = True

    def clean(self):
        cleaned_data = super().clean()
        for nombre in COMPETENCIAS:
            valor = cleaned_data.get(nombre)
            if valor is not None and not (Decimal("1.0") <= valor <= Decimal("7.0")):
                self.add_error(nombre, "El puntaje debe estar entre 1.0 y 7.0.")
        return cleaned_data


class EvaluacionInformeForm(forms.ModelForm):
    class Meta:
        model = EvaluacionInforme
        fields = ["observaciones"]
        labels = {"observaciones": "Observaciones"}
        widgets = {
            "observaciones": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def __init__(self, *args, evaluacion=None, **kwargs):
        if evaluacion is not None:
            kwargs.setdefault("instance", evaluacion)
        super().__init__(*args, **kwargs)
        self.evaluacion = self.instance if self.instance.pk else evaluacion
        self.indicadores = []
        nombres = []
        if self.evaluacion is not None and self.evaluacion.pk:
            puntajes = dict(
                self.evaluacion.puntajes.values_list("indicador_id", "puntaje")
            )
            secciones = self.evaluacion.rubrica.secciones.prefetch_related("indicadores")
            for seccion in secciones:
                for indicador in seccion.indicadores.all():
                    nombre = f"puntaje_{indicador.pk}"
                    self.indicadores.append(indicador)
                    nombres.append(nombre)
                    inicial = puntajes.get(indicador.pk)
                    self.fields[nombre] = forms.ChoiceField(
                        label=f"{seccion.tipo}: {indicador.indicador}",
                        choices=[
                            ("0", "0 puntos"),
                            ("1", "1 punto"),
                            ("2", "2 puntos"),
                        ],
                        widget=forms.RadioSelect,
                        required=False,
                        initial="" if inicial is None else str(inicial),
                    )
        self.order_fields(nombres + ["observaciones"])

    def puntajes(self):
        resultado = {}
        for indicador in self.indicadores:
            valor = self.cleaned_data.get(f"puntaje_{indicador.pk}")
            resultado[indicador.pk] = int(valor) if valor not in ("", None) else None
        return resultado

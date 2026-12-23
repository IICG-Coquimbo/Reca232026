from decimal import Decimal

from django import forms

from .models import EvaluacionInforme, EvaluacionSupervisor


class SubirRubricaForm(forms.Form):
    archivo = forms.FileField(
        label="Rúbrica (.xlsx)",
        help_text="Formato .xlsx (Excel), máximo 10 MB.",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )


class EvaluacionSupervisorForm(forms.ModelForm):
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

    class Meta:
        model = EvaluacionSupervisor
        fields = [
            "horas_confirmadas",
            "comunicacion",
            "trabajo_equipo",
            "responsabilidad",
            "etica",
            "resolucion_problemas",
            "aprendizaje",
            "herramientas",
            "orientacion_logro",
            "comentarios",
        ]
        labels = {
            "horas_confirmadas": "Confirmo las horas cumplidas",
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
            "comentarios": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "comunicacion": forms.NumberInput(attrs={"class": "form-control", "min": "1.0", "max": "7.0", "step": "0.1"}),
            "trabajo_equipo": forms.NumberInput(attrs={"class": "form-control", "min": "1.0", "max": "7.0", "step": "0.1"}),
            "responsabilidad": forms.NumberInput(attrs={"class": "form-control", "min": "1.0", "max": "7.0", "step": "0.1"}),
            "etica": forms.NumberInput(attrs={"class": "form-control", "min": "1.0", "max": "7.0", "step": "0.1"}),
            "resolucion_problemas": forms.NumberInput(attrs={"class": "form-control", "min": "1.0", "max": "7.0", "step": "0.1"}),
            "aprendizaje": forms.NumberInput(attrs={"class": "form-control", "min": "1.0", "max": "7.0", "step": "0.1"}),
            "herramientas": forms.NumberInput(attrs={"class": "form-control", "min": "1.0", "max": "7.0", "step": "0.1"}),
            "orientacion_logro": forms.NumberInput(attrs={"class": "form-control", "min": "1.0", "max": "7.0", "step": "0.1"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nombre in self.COMPETENCIAS:
            campo = self.fields[nombre]
            campo.required = True
            campo.min_value = Decimal("1.0")
            campo.max_value = Decimal("7.0")
            campo.help_text = "Escala de 1,0 a 7,0."


class EvaluacionInformeForm(forms.ModelForm):
    """Formulario de evaluación del informe.

    La vista debe pasar la evaluacion con el argumento ``evaluacion``
    (por ejemplo en get_form_kwargs). Se agrega un campo RadioSelect
    0/1/2 por cada indicador de la rubrica, con el nombre
    ``indicador_<id>``. El atributo ``secciones`` agrupa los campos por
    seccion para dibujarlos en el template. Use
    ``puntajes_para_guardar()`` para obtener el diccionario que espera
    ``guardar_puntajes``.
    """

    class Meta:
        model = EvaluacionInforme
        fields = ["observaciones"]
        labels = {"observaciones": "Observaciones"}
        widgets = {
            "observaciones": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def __init__(self, *args, evaluacion=None, **kwargs):
        super().__init__(*args, **kwargs)
        if evaluacion is None and self.instance and self.instance.pk:
            evaluacion = self.instance
        self.evaluacion = evaluacion
        self.secciones = []
        if evaluacion is None:
            return

        self.initial["observaciones"] = evaluacion.observaciones
        self.fields["observaciones"].initial = evaluacion.observaciones

        puntajes = {p.indicador_id: p for p in evaluacion.puntajes.select_related("indicador")}
        secciones = evaluacion.rubrica.secciones.prefetch_related("indicadores").order_by("orden")
        for seccion in secciones:
            indicadores = []
            for indicador in seccion.indicadores.all():
                nombre = f"indicador_{indicador.id}"
                puntaje = puntajes.get(indicador.id)
                self.fields[nombre] = forms.ChoiceField(
                    label=indicador.indicador,
                    choices=[(0, "0"), (1, "1"), (2, "2")],
                    required=False,
                    initial=puntaje.puntaje if puntaje and puntaje.puntaje is not None else None,
                    widget=forms.RadioSelect,
                    help_text=indicador.criterio or "",
                )
                indicadores.append(
                    {
                        "indicador": indicador,
                        "campo": self[nombre],
                        "puntaje": puntaje,
                    }
                )
            self.secciones.append({"seccion": seccion, "indicadores": indicadores})

    def puntajes_para_guardar(self):
        resultado = {}
        for nombre, valor in self.cleaned_data.items():
            if nombre.startswith("indicador_"):
                indicador_id = int(nombre.split("_", 1)[1])
                resultado[indicador_id] = int(valor) if valor not in (None, "") else None
        return resultado

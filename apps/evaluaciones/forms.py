"""Formularios de la app evaluaciones.

La vista llama a las funciones de apps/evaluaciones/servicios.py y muestra
el ValidationError en el formulario. En particular:
- EvaluacionSupervisorForm se usa con instance=EvaluacionSupervisor y la
  vista pasa form.cleaned_data a responder_evaluacion_supervisor(token, datos).
- EvaluacionInformeForm se usa con instance=evaluacion (o
  EvaluacionInformeForm(..., evaluacion=evaluacion)); form.puntajes()
  devuelve el diccionario {id_indicador: 0/1/2 o None} que espera
  guardar_puntajes(evaluacion, puntajes, observaciones, usuario), y
  form.cleaned_data["observaciones"] entrega las observaciones.
"""

from decimal import Decimal

from django import forms

from apps.evaluaciones.models import EvaluacionInforme, EvaluacionSupervisor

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


class SubirRubricaForm(forms.Form):
    archivo = forms.FileField(
        label="Archivo Excel",
        help_text="Formato aceptado: Excel (.xlsx), máximo 10 MB.",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
    )


class EvaluacionSupervisorForm(forms.ModelForm):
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
            "horas_confirmadas": "Confirmo que se cumplieron las horas acordadas",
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
            "horas_confirmadas": forms.CheckboxInput(
                attrs={"class": "form-check-input"}
            ),
            "comunicacion": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.1", "min": "1.0", "max": "7.0"}
            ),
            "trabajo_equipo": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.1", "min": "1.0", "max": "7.0"}
            ),
            "responsabilidad": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.1", "min": "1.0", "max": "7.0"}
            ),
            "etica": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.1", "min": "1.0", "max": "7.0"}
            ),
            "resolucion_problemas": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.1", "min": "1.0", "max": "7.0"}
            ),
            "aprendizaje": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.1", "min": "1.0", "max": "7.0"}
            ),
            "herramientas": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.1", "min": "1.0", "max": "7.0"}
            ),
            "orientacion_logro": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.1", "min": "1.0", "max": "7.0"}
            ),
            "comentarios": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nombre in COMPETENCIAS:
            campo = self.fields[nombre]
            campo.required = True
            campo.min_value = Decimal("1.0")
            campo.max_value = Decimal("7.0")
            campo.help_text = "Valor entre 1.0 y 7.0."


class EvaluacionInformeForm(forms.ModelForm):
    """Evaluacion del informe: observaciones + un RadioSelect 0/1/2 por indicador.

    Los campos de indicador se llaman puntaje_<id_indicador> y se agregan en
    orden por seccion e indicador. Se guarda self.secciones con la lista
    [(seccion, [nombres_de_campos]), ...] por si la vista la necesita.
    """

    class Meta:
        model = EvaluacionInforme
        fields = ["observaciones"]
        labels = {"observaciones": "Observaciones"}
        widgets = {
            "observaciones": forms.Textarea(
                attrs={"class": "form-control", "rows": 3}
            ),
        }

    def __init__(self, *args, **kwargs):
        evaluacion = kwargs.pop("evaluacion", None)
        if evaluacion is not None and "instance" not in kwargs:
            kwargs["instance"] = evaluacion
        super().__init__(*args, **kwargs)
        self.evaluacion = self.instance if self.instance and self.instance.pk else None
        self.secciones = []
        if not self.evaluacion:
            return

        puntajes = {
            puntaje.indicador_id: puntaje.puntaje
            for puntaje in self.evaluacion.puntajes.all()
        }
        for seccion in self.evaluacion.rubrica.secciones.prefetch_related("indicadores"):
            nombres = []
            for indicador in seccion.indicadores.all():
                nombre = f"puntaje_{indicador.id}"
                valor = puntajes.get(indicador.id)
                self.fields[nombre] = forms.ChoiceField(
                    label=f"{seccion.tipo}: {indicador.indicador}",
                    choices=[
                        ("", "Sin puntaje"),
                        ("0", "0"),
                        ("1", "1"),
                        ("2", "2"),
                    ],
                    required=False,
                    initial="" if valor is None else str(valor),
                    widget=forms.RadioSelect,
                )
                nombres.append(nombre)
            self.secciones.append((seccion, nombres))

        campo_observaciones = self.fields.pop("observaciones")
        self.fields["observaciones"] = campo_observaciones

    def puntajes(self):
        """Devuelve {id_indicador: 0, 1, 2 o None} con los valores del formulario."""
        resultado = {}
        datos = getattr(self, "cleaned_data", {})
        for nombre in self.fields:
            if not nombre.startswith("puntaje_"):
                continue
            indicador_id = int(nombre.split("_", 1)[1])
            valor = datos.get(nombre, self[nombre].value())
            if valor in (None, ""):
                resultado[indicador_id] = None
            else:
                try:
                    resultado[indicador_id] = int(valor)
                except (TypeError, ValueError):
                    resultado[indicador_id] = None
        return resultado

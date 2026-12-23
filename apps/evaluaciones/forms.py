from django import forms

from apps.evaluaciones.models import Rubrica


class SubirRubricaForm(forms.Form):
    archivo = forms.FileField(
        label="Rubrica (Excel)",
        widget=forms.ClearableFileInput(attrs={"class": "form-control"}),
        help_text="Formato aceptado: .xlsx (hasta 10 MB)",
    )


class EvaluacionInformeForm(forms.Form):
    observaciones = forms.CharField(
        label="Observaciones",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        required=False,
    )

    def __init__(self, *args, rubrica=None, **kwargs):
        super().__init__(*args, **kwargs)
        if rubrica is None:
            return
        for seccion in rubrica.secciones.all().order_by("orden"):
            for indicador in seccion.indicadores.all().order_by("orden"):
                nombre_campo = f"puntaje_{indicador.id}"
                self.fields[nombre_campo] = forms.ChoiceField(
                    label=f"{indicador.indicador[:60]}..."
                    if len(indicador.indicador) > 60
                    else indicador.indicador,
                    choices=[(0, "0"), (1, "1"), (2, "2")],
                    widget=forms.RadioSelect,
                    required=False,
                    help_text=indicador.criterio or "",
                )

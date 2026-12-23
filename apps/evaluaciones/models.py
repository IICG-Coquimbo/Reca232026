from django.contrib.auth.models import User
from django.db import models

from apps.practicas.models import Practica


class Rubrica(models.Model):
    nombre = models.CharField(max_length=200)
    carrera = models.CharField(max_length=150, blank=True)
    resultados_aprendizaje = models.TextField(blank=True)
    archivo = models.FileField(upload_to="rubricas/")
    exigencia = models.DecimalField(max_digits=3, decimal_places=2, default=0.60)
    activa = models.BooleanField(default=False)
    creada = models.DateTimeField(auto_now_add=True)
    creada_por = models.ForeignKey(User, related_name="rubricas_creadas", null=True, blank=True,
                                   on_delete=models.SET_NULL)

    def __str__(self):
        return self.nombre


class SeccionRubrica(models.Model):
    rubrica = models.ForeignKey(Rubrica, related_name="secciones", on_delete=models.CASCADE)
    orden = models.PositiveIntegerField()
    tipo = models.CharField(max_length=80)
    ponderacion = models.DecimalField(max_digits=5, decimal_places=4)

    class Meta:
        ordering = ["orden"]

    def __str__(self):
        return f"{self.tipo} ({self.ponderacion})"


class IndicadorRubrica(models.Model):
    seccion = models.ForeignKey(SeccionRubrica, related_name="indicadores", on_delete=models.CASCADE)
    orden = models.PositiveIntegerField()
    resultado_aprendizaje = models.CharField(max_length=250, blank=True)
    apartado = models.CharField(max_length=150, blank=True)
    indicador = models.TextField()
    criterio = models.TextField(blank=True)
    descripcion_0 = models.TextField()
    descripcion_1 = models.TextField()
    descripcion_2 = models.TextField()

    class Meta:
        ordering = ["orden"]

    def __str__(self):
        return self.indicador[:60]


class EvaluacionInforme(models.Model):
    class Estado(models.TextChoices):
        BORRADOR = "borrador", "Borrador"
        ENVIADA = "enviada", "Enviada"

    practica = models.ForeignKey(Practica, related_name="evaluaciones_informe", on_delete=models.CASCADE)
    rubrica = models.ForeignKey(Rubrica, related_name="evaluaciones", on_delete=models.PROTECT)
    docente = models.ForeignKey(User, related_name="evaluaciones_realizadas", on_delete=models.PROTECT)
    numero = models.PositiveIntegerField(default=1)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.BORRADOR)
    observaciones = models.TextField(blank=True)
    nota = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    porcentaje = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    enviada_en = models.DateTimeField(null=True, blank=True)
    creada = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Evaluación {self.numero} de {self.practica}"


class PuntajeIndicador(models.Model):
    evaluacion = models.ForeignKey(EvaluacionInforme, related_name="puntajes", on_delete=models.CASCADE)
    indicador = models.ForeignKey(IndicadorRubrica, related_name="puntajes", on_delete=models.PROTECT)
    puntaje = models.PositiveSmallIntegerField(null=True, blank=True)
    comentario = models.CharField(max_length=250, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["evaluacion", "indicador"], name="puntaje_unico_por_indicador"),
        ]

    def __str__(self):
        return f"{self.indicador}: {self.puntaje}"


class EvaluacionSupervisor(models.Model):
    """Instrumento provisional de competencias genéricas (1.0 a 7.0)."""
    practica = models.OneToOneField(Practica, related_name="evaluacion_supervisor", on_delete=models.CASCADE)
    token = models.CharField(max_length=36, unique=True)
    solicitada_en = models.DateTimeField(auto_now_add=True)
    respondida_en = models.DateTimeField(null=True, blank=True)
    horas_confirmadas = models.BooleanField(default=False)
    comunicacion = models.DecimalField(max_digits=2, decimal_places=1, null=True, blank=True)
    trabajo_equipo = models.DecimalField(max_digits=2, decimal_places=1, null=True, blank=True)
    responsabilidad = models.DecimalField(max_digits=2, decimal_places=1, null=True, blank=True)
    etica = models.DecimalField(max_digits=2, decimal_places=1, null=True, blank=True)
    resolucion_problemas = models.DecimalField(max_digits=2, decimal_places=1, null=True, blank=True)
    aprendizaje = models.DecimalField(max_digits=2, decimal_places=1, null=True, blank=True)
    herramientas = models.DecimalField(max_digits=2, decimal_places=1, null=True, blank=True)
    orientacion_logro = models.DecimalField(max_digits=2, decimal_places=1, null=True, blank=True)
    comentarios = models.TextField(blank=True)
    nota = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)

    def __str__(self):
        return f"Evaluación del supervisor de {self.practica}"

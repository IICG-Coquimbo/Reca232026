from django.db import models

from apps.practicas.models import Practica


class Notificacion(models.Model):
    practica = models.ForeignKey(Practica, related_name="notificaciones", null=True, blank=True,
                                 on_delete=models.SET_NULL)
    destinatario = models.EmailField()
    asunto = models.CharField(max_length=200)
    cuerpo = models.TextField()
    tipo = models.CharField(max_length=30)
    enviada = models.BooleanField(default=False)
    error = models.CharField(max_length=200, blank=True)
    fecha = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.asunto} -> {self.destinatario}"

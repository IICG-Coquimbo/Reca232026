from django.contrib.auth.models import User
from django.db import models


class PerfilUsuario(models.Model):
    usuario = models.OneToOneField(User, related_name="perfil", on_delete=models.CASCADE)
    rut = models.CharField(max_length=12)
    telefono = models.CharField(max_length=20, blank=True)
    anio_ingreso = models.PositiveIntegerField(null=True, blank=True)
    nivel_estudios = models.CharField(max_length=40, blank=True)

    def __str__(self):
        return f"Perfil de {self.usuario.get_full_name() or self.usuario.username}"

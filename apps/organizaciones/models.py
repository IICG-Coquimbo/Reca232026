from django.db import models


class Empresa(models.Model):
    class Actividad(models.TextChoices):
        AGROPECUARIA = "agropecuaria", "Agropecuaria y silvícola"
        PESCA = "pesca", "Pesca y acuicultura"
        MINERIA = "mineria", "Minería"
        INDUSTRIA = "industria", "Industria manufacturera"
        ELECTRICIDAD = "electricidad", "Electricidad, gas y agua"
        CONSTRUCCION = "construccion", "Construcción"
        COMERCIO = "comercio", "Comercio"
        TURISMO = "turismo", "Turismo, hotelería y restaurantes"
        TRANSPORTE = "transporte", "Transporte y logística"
        TI = "ti", "Tecnologías de información"
        FINANCIEROS = "financieros", "Servicios financieros y seguros"
        PROFESIONALES = "profesionales", "Servicios profesionales"
        INMOBILIARIAS = "inmobiliarias", "Actividades inmobiliarias"
        EDUCACION = "educacion", "Educación"
        SALUD = "salud", "Salud y servicios sociales"
        ADMINISTRACION = "administracion", "Administración pública"
        OTRA = "otra", "Otra"

    class Tamano(models.TextChoices):
        MICRO = "micro", "Micro"
        PEQUENA = "pequena", "Pequeña"
        MEDIANA = "mediana", "Mediana"
        GRANDE = "grande", "Grande"

    class Naturaleza(models.TextChoices):
        PUBLICA = "publica", "Pública"
        PRIVADA = "privada", "Privada"
        SIN_FINES = "sin_fines", "Sin fines de lucro"

    nombre = models.CharField(max_length=150)
    rut = models.CharField(max_length=12, unique=True)
    direccion = models.CharField(max_length=200)
    telefono = models.CharField(max_length=20, blank=True)
    actividad = models.CharField(max_length=20, choices=Actividad.choices)
    actividad_otra = models.CharField(max_length=100, blank=True)
    trabajadores = models.CharField(max_length=10, choices=Tamano.choices)
    ventas = models.CharField(max_length=10, choices=Tamano.choices)
    naturaleza = models.CharField(max_length=10, choices=Naturaleza.choices)

    def __str__(self):
        return self.nombre


class Supervisor(models.Model):
    empresa = models.ForeignKey(Empresa, related_name="supervisores", on_delete=models.CASCADE)
    nombre = models.CharField(max_length=150)
    cargo = models.CharField(max_length=100)
    area = models.CharField(max_length=100, blank=True)
    correo = models.EmailField()
    telefono = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return f"{self.nombre} ({self.empresa})"

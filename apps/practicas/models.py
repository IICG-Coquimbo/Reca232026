from django.contrib.auth.models import User
from django.db import models

from apps.organizaciones.models import Empresa, Supervisor


class Estado(models.TextChoices):
    BORRADOR = "borrador", "Borrador"
    ENVIADA = "enviada", "Enviada"
    EN_REVISION = "en_revision", "En revisión"
    CON_OBSERVACIONES = "con_observaciones", "Con observaciones"
    RECHAZADA = "rechazada", "Rechazada"
    CANCELADA = "cancelada", "Cancelada"
    APROBADA = "aprobada", "Aprobada"
    AUTORIZADA = "autorizada", "Autorizada"
    EN_DESARROLLO = "en_desarrollo", "En desarrollo"
    TERMINO_NOTIFICADO = "termino_notificado", "Término notificado"
    INFORME_RECIBIDO = "informe_recibido", "Informe recibido"
    EN_EVALUACION = "en_evaluacion", "En evaluación"
    INFORME_PENDIENTE = "informe_pendiente", "Informe con correcciones"
    REPROBADA = "reprobada", "Reprobada"
    FINALIZADA = "finalizada", "Finalizada"


class ProcesoAcademico(models.Model):
    nombre = models.CharField(max_length=80)
    fecha_limite_postulacion = models.DateField()
    fecha_cierre_registro = models.DateField()
    horas_minimas = models.PositiveIntegerField(default=420)
    dias_habiles_anticipacion = models.PositiveIntegerField(default=5)
    nota_minima = models.DecimalField(max_digits=3, decimal_places=1, default=5.0)
    peso_informe = models.PositiveIntegerField(default=70)
    peso_supervisor = models.PositiveIntegerField(default=30)
    encuesta_desde = models.DateField()
    activo = models.BooleanField(default=True)

    def __str__(self):
        return self.nombre


class Practica(models.Model):
    class Modalidad(models.TextChoices):
        PRESENCIAL = "presencial", "Presencial"
        ONLINE = "online", "Online"
        HIBRIDA = "hibrida", "Híbrida"

    class ComoConsiguio(models.TextChoices):
        ECIEM = "eciem", "Por ECIEM"
        DIRECTA = "directa", "Postulación directa"
        PORTAL = "portal", "Portal de empleo"
        CONTACTOS = "contactos", "Contactos personales"
        OTRO = "otro", "Otro"

    estudiante = models.ForeignKey(User, related_name="practicas", on_delete=models.PROTECT)
    proceso = models.ForeignKey(ProcesoAcademico, related_name="practicas", on_delete=models.PROTECT)
    empresa = models.ForeignKey(Empresa, related_name="practicas", on_delete=models.PROTECT)
    supervisor = models.ForeignKey(Supervisor, related_name="practicas", on_delete=models.PROTECT)
    docente = models.ForeignKey(User, related_name="practicas_asignadas", null=True, blank=True,
                                on_delete=models.SET_NULL)
    como_consiguio = models.CharField(max_length=10, choices=ComoConsiguio.choices)
    como_consiguio_otro = models.CharField(max_length=100, blank=True)
    modalidad = models.CharField(max_length=10, choices=Modalidad.choices)
    supervision_remota = models.CharField(max_length=200, blank=True)
    plataforma = models.CharField(max_length=60, blank=True)
    fecha_inicio = models.DateField(null=True, blank=True)
    fecha_termino = models.DateField(null=True, blank=True)
    total_horas = models.PositiveIntegerField(null=True, blank=True)
    dias_trabajo = models.CharField(max_length=80, blank=True)
    horario = models.CharField(max_length=120, blank=True)
    colacion = models.CharField(max_length=60, blank=True)
    estado = models.CharField(max_length=25, choices=Estado.choices, default=Estado.BORRADOR)
    fecha_recepcion = models.DateField(null=True, blank=True)
    fecha_limite_revision = models.DateField(null=True, blank=True)
    fecha_limite_correccion = models.DateField(null=True, blank=True)
    fecha_aviso_termino = models.DateField(null=True, blank=True)
    fecha_entrega_informe = models.DateField(null=True, blank=True)
    recepcion_formalizada = models.BooleanField(default=False)
    encuesta_respondida = models.BooleanField(default=False)
    nota_final = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    registrada_en_banner = models.BooleanField(default=False)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [
            ("recibir_practica", "Puede recibir postulaciones"),
            ("resolver_practica", "Puede aprobar, observar o rechazar"),
            ("gestionar_cierre", "Puede gestionar el cierre de prácticas"),
            ("asignar_docente", "Puede asignar docente evaluador"),
            ("evaluar_informe", "Puede evaluar informes"),
            ("gestionar_rubrica", "Puede subir y activar rúbricas"),
            ("ver_reportes", "Puede ver reportes"),
        ]

    def __str__(self):
        return f"Práctica de {self.estudiante.get_full_name() or self.estudiante.username} ({self.get_estado_display()})"


class Documento(models.Model):
    class Tipo(models.TextChoices):
        FORMULARIO = "formulario", "Formulario de inscripción (Word)"
        FORMULARIO_FIRMADO = "formulario_firmado", "Formulario firmado (PDF)"
        PLAN = "plan", "Plan de práctica (Word)"
        PLAN_FIRMADO = "plan_firmado", "Plan firmado (PDF)"
        CARTA = "carta", "Carta de aceptación y compromiso"
        CARTA_FIRMADA = "carta_firmada", "Carta firmada por la empresa"
        CONSTANCIA = "constancia", "Constancia de término"
        CONSTANCIA_FIRMADA = "constancia_firmada", "Constancia firmada"
        INFORME = "informe", "Informe de práctica"
        ANEXOS = "anexos", "Anexos del informe"

    practica = models.ForeignKey(Practica, related_name="documentos", on_delete=models.CASCADE)
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    archivo = models.FileField(upload_to="practicas/%Y/%m/")
    version = models.PositiveIntegerField(default=1)
    subido_por = models.ForeignKey(User, related_name="documentos_subidos", null=True, blank=True,
                                   on_delete=models.SET_NULL)
    fecha = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.get_tipo_display()} v{self.version}"


class PlanPractica(models.Model):
    practica = models.OneToOneField(Practica, related_name="plan", on_delete=models.CASCADE)
    objetivo_general = models.TextField()
    software = models.TextField(blank=True)
    fecha_inicio = models.DateField(null=True, blank=True)
    fecha_termino = models.DateField(null=True, blank=True)
    total_horas = models.PositiveIntegerField(null=True, blank=True)

    def __str__(self):
        return f"Plan de {self.practica}"


class ItemPlan(models.Model):
    class Tipo(models.TextChoices):
        OBJETIVO = "objetivo", "Objetivo específico"
        ACTIVIDAD = "actividad", "Actividad"
        PRODUCTO = "producto", "Producto"

    plan = models.ForeignKey(PlanPractica, related_name="items", on_delete=models.CASCADE)
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    codigo = models.CharField(max_length=10)
    texto = models.TextField()

    def __str__(self):
        return f"{self.codigo}: {self.texto[:40]}"


class BitacoraSemana(models.Model):
    practica = models.ForeignKey(Practica, related_name="bitacoras", on_delete=models.CASCADE)
    semana = models.PositiveIntegerField()
    fecha_inicio_semana = models.DateField()
    horas = models.PositiveIntegerField()
    actividades = models.TextField()
    herramientas = models.TextField(blank=True)
    dificultades = models.TextField(blank=True)
    soluciones = models.TextField(blank=True)
    resultados = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["practica", "semana"], name="bitacora_unica_por_semana"),
        ]

    def __str__(self):
        return f"Semana {self.semana} ({self.horas} h)"


class HistorialEtapa(models.Model):
    practica = models.ForeignKey(Practica, related_name="historial", on_delete=models.CASCADE)
    estado = models.CharField(max_length=25, choices=Estado.choices)
    comentario = models.TextField(blank=True)
    fecha = models.DateTimeField(auto_now_add=True)
    usuario = models.ForeignKey(User, related_name="cambios_practica", null=True, blank=True,
                                on_delete=models.SET_NULL)

    def __str__(self):
        return f"{self.get_estado_display()} ({self.fecha:%d-%m-%Y})"

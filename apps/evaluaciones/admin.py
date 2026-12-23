from django.contrib import admin

from .models import (EvaluacionInforme, EvaluacionSupervisor, IndicadorRubrica,
                     PuntajeIndicador, Rubrica, SeccionRubrica)


class SeccionInline(admin.TabularInline):
    model = SeccionRubrica
    extra = 0


@admin.register(Rubrica)
class RubricaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "exigencia", "activa", "creada")
    inlines = [SeccionInline]


class IndicadorInline(admin.StackedInline):
    model = IndicadorRubrica
    extra = 0


@admin.register(SeccionRubrica)
class SeccionRubricaAdmin(admin.ModelAdmin):
    list_display = ("tipo", "rubrica", "orden", "ponderacion")
    inlines = [IndicadorInline]


class PuntajeInline(admin.TabularInline):
    model = PuntajeIndicador
    extra = 0


@admin.register(EvaluacionInforme)
class EvaluacionInformeAdmin(admin.ModelAdmin):
    list_display = ("practica", "numero", "docente", "estado", "nota")
    list_filter = ("estado",)
    inlines = [PuntajeInline]


@admin.register(EvaluacionSupervisor)
class EvaluacionSupervisorAdmin(admin.ModelAdmin):
    list_display = ("practica", "solicitada_en", "respondida_en", "nota")

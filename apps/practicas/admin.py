from django.contrib import admin

from .models import (BitacoraSemana, Documento, HistorialEtapa, ItemPlan, PlanPractica,
                     Practica, ProcesoAcademico)


@admin.register(ProcesoAcademico)
class ProcesoAcademicoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "fecha_limite_postulacion", "horas_minimas", "nota_minima", "activo")


class DocumentoInline(admin.TabularInline):
    model = Documento
    extra = 0


@admin.register(Practica)
class PracticaAdmin(admin.ModelAdmin):
    list_display = ("estudiante", "empresa", "estado", "fecha_inicio", "fecha_termino", "docente")
    list_filter = ("estado", "modalidad", "proceso")
    search_fields = ("estudiante__username", "estudiante__last_name", "empresa__nombre")
    inlines = [DocumentoInline]


class ItemPlanInline(admin.TabularInline):
    model = ItemPlan
    extra = 0


@admin.register(PlanPractica)
class PlanPracticaAdmin(admin.ModelAdmin):
    list_display = ("practica", "fecha_inicio", "fecha_termino", "total_horas")
    inlines = [ItemPlanInline]


@admin.register(Documento)
class DocumentoAdmin(admin.ModelAdmin):
    list_display = ("practica", "tipo", "version", "subido_por", "fecha")
    list_filter = ("tipo",)


@admin.register(BitacoraSemana)
class BitacoraSemanaAdmin(admin.ModelAdmin):
    list_display = ("practica", "semana", "fecha_inicio_semana", "horas")


@admin.register(HistorialEtapa)
class HistorialEtapaAdmin(admin.ModelAdmin):
    list_display = ("practica", "estado", "usuario", "fecha")
    list_filter = ("estado",)

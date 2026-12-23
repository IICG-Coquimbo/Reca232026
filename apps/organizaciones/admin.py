from django.contrib import admin

from .models import Empresa, Supervisor


class SupervisorInline(admin.TabularInline):
    model = Supervisor
    extra = 0


@admin.register(Empresa)
class EmpresaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "rut", "actividad", "trabajadores", "naturaleza")
    list_filter = ("actividad", "trabajadores", "naturaleza")
    search_fields = ("nombre", "rut")
    inlines = [SupervisorInline]


@admin.register(Supervisor)
class SupervisorAdmin(admin.ModelAdmin):
    list_display = ("nombre", "empresa", "cargo", "correo")
    search_fields = ("nombre", "correo", "empresa__nombre")

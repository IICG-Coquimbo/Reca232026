from django.contrib import admin

from .models import Notificacion


@admin.register(Notificacion)
class NotificacionAdmin(admin.ModelAdmin):
    list_display = ("asunto", "destinatario", "tipo", "enviada", "fecha")
    list_filter = ("tipo", "enviada")

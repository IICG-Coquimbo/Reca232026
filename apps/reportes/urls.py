from django.urls import path

from . import views

app_name = "reportes"

urlpatterns = [
    path("reportes/", views.ReportePanelView.as_view(), name="reporte_panel"),
]

"""URLs de la app evaluaciones (RF-16, RF-17, RF-20 a RF-23)."""

from django.urls import path

from . import views

app_name = "evaluaciones"

urlpatterns = [
    path("rubricas/", views.RubricaListView.as_view(), name="rubrica_list"),
    path(
        "rubricas/subir/",
        views.RubricaSubirView.as_view(),
        name="rubrica_subir",
    ),
    path(
        "rubricas/<int:pk>/",
        views.RubricaDetailView.as_view(),
        name="rubrica_detail",
    ),
    path(
        "rubricas/<int:pk>/activar/",
        views.RubricaActivarView.as_view(),
        name="rubrica_activar",
    ),
    path(
        "evaluaciones/",
        views.EvaluacionListView.as_view(),
        name="evaluacion_list",
    ),
    path(
        "evaluaciones/<int:pk>/",
        views.EvaluacionInformeFormView.as_view(),
        name="evaluacion_form",
    ),
    path(
        "supervisor/<str:token>/",
        views.SupervisorEvaluarView.as_view(),
        name="supervisor_evaluar",
    ),
]

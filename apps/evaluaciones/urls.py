from django.urls import path

from . import views

app_name = "evaluaciones"

urlpatterns = [
    path("rubricas/", views.RubricaListView.as_view(), name="rubrica_list"),
    path("rubricas/subir/", views.RubricaSubirView.as_view(), name="rubrica_subir"),
    path("rubricas/<int:pk>/", views.RubricaDetailView.as_view(), name="rubrica_detail"),
    path("rubricas/<int:pk>/activar/", views.RubricaActivarView.as_view(), name="rubrica_activar"),
    path("evaluaciones/", views.EvaluacionInformeListView.as_view(), name="evaluacion_list"),
    path("evaluaciones/<int:pk>/", views.EvaluacionInformeEvaluarView.as_view(), name="evaluacion_form"),
    path("supervisor/<str:token>/", views.EvaluacionSupervisorResponderView.as_view(), name="supervisor_evaluar"),
]

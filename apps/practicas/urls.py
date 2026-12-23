from django.urls import path

from apps.practicas import views

app_name = "practicas"

urlpatterns = [
    path("practicas/", views.PracticaListView.as_view(), name="practica_list"),
    path("practica/", views.PracticaDetailView.as_view(), name="practica_detail"),
    path(
        "practica/importar-formulario/",
        views.PracticaImportarFormularioView.as_view(),
        name="formulario_importar",
    ),
    path(
        "practica/<int:pk>/editar/",
        views.PracticaEditarView.as_view(),
        name="practica_editar",
    ),
    path(
        "practica/<int:pk>/empresa/",
        views.EmpresaEditarView.as_view(),
        name="empresa_editar",
    ),
    path(
        "practica/<int:pk>/importar-plan/",
        views.PracticaImportarPlanView.as_view(),
        name="plan_importar",
    ),
    path(
        "practica/<int:pk>/documento/",
        views.DocumentoSubirView.as_view(),
        name="documento_subir",
    ),
    path(
        "practica/<int:pk>/enviar/",
        views.PostulacionEnviarView.as_view(),
        name="postulacion_enviar",
    ),
    path(
        "documentos/<int:pk>/",
        views.DocumentoDescargarView.as_view(),
        name="documento_descargar",
    ),
    path("bitacora/", views.BitacoraListView.as_view(), name="bitacora_list"),
    path(
        "bitacora/nueva/",
        views.BitacoraCreateView.as_view(),
        name="bitacora_create",
    ),
    path(
        "bitacora/<int:pk>/editar/",
        views.BitacoraUpdateView.as_view(),
        name="bitacora_update",
    ),
    path(
        "practica/<int:pk>/termino/",
        views.TerminoNotificarView.as_view(),
        name="termino_notificar",
    ),
    path(
        "practica/<int:pk>/informe/",
        views.InformeEntregarView.as_view(),
        name="informe_entregar",
    ),
    path(
        "postulaciones/",
        views.PostulacionListView.as_view(),
        name="postulacion_list",
    ),
    path(
        "cierre/",
        views.CierreListView.as_view(),
        name="cierre_list",
    ),
    path(
        "informes/",
        views.InformeListView.as_view(),
        name="informe_list",
    ),
]

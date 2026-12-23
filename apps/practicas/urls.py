"""URLs de la app practicas (RF-03 a RF-27)."""

from django.urls import path

from . import views

app_name = "practicas"

urlpatterns = [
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
        views.PlanImportarView.as_view(),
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
        "postulaciones/<int:pk>/",
        views.PostulacionDetailView.as_view(),
        name="postulacion_detail",
    ),
    path(
        "postulaciones/<int:pk>/recibir/",
        views.PostulacionRecibirView.as_view(),
        name="postulacion_recibir",
    ),
    path(
        "postulaciones/<int:pk>/resolver/",
        views.PostulacionResolverView.as_view(),
        name="postulacion_resolver",
    ),
    path(
        "postulaciones/<int:pk>/carta/",
        views.CartaEnviarView.as_view(),
        name="carta_enviar",
    ),
    path(
        "postulaciones/<int:pk>/autorizar/",
        views.InicioAutorizarView.as_view(),
        name="inicio_autorizar",
    ),
    path("cierre/", views.CierreListView.as_view(), name="cierre_list"),
    path(
        "cierre/plazos/",
        views.PlazosProcesarView.as_view(),
        name="plazos_procesar",
    ),
    path(
        "cierre/<int:pk>/constancia/",
        views.ConstanciaEnviarView.as_view(),
        name="constancia_enviar",
    ),
    path(
        "cierre/<int:pk>/encuesta/",
        views.EncuestaRegistrarView.as_view(),
        name="encuesta_registrar",
    ),
    path(
        "cierre/<int:pk>/solicitar-supervisor/",
        views.SupervisorSolicitarView.as_view(),
        name="supervisor_solicitar",
    ),
    path(
        "cierre/<int:pk>/formalizar/",
        views.RecepcionFormalizarView.as_view(),
        name="recepcion_formalizar",
    ),
    path(
        "cierre/<int:pk>/banner/",
        views.BannerRegistrarView.as_view(),
        name="banner_registrar",
    ),
    path("informes/", views.InformeListView.as_view(), name="informe_list"),
    path(
        "informes/<int:pk>/asignar/",
        views.DocenteAsignarView.as_view(),
        name="docente_asignar",
    ),
]

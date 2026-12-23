from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, re_path
from apps.inicio.views import HomeView

urlpatterns = [
    re_path(r"^admin/", admin.site.urls),
    re_path(r"^$", HomeView.as_view(), name="inicio"),
    re_path(r"^", include("apps.cuentas.urls")),
    re_path(r"^", include("apps.evaluaciones.urls")),
    re_path(r"^", include("apps.reportes.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, re_path, include

from apps.inicio.views import HomeView

urlpatterns = [
    path("admin/", admin.site.urls),
    re_path(r"^$", HomeView.as_view(), name="inicio"),
    re_path(r"^cuentas/", include("apps.cuentas.urls")),
    re_path(r"^", include("apps.practicas.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

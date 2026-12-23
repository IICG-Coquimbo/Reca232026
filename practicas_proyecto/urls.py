from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import re_path

from apps.inicio.views import HomeView

urlpatterns = [
    re_path(r"^admin/", admin.site.urls),
    re_path(r"^$", HomeView.as_view(), name="inicio"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

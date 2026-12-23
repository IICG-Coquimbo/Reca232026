from django.urls import path

from apps.inicio import views

urlpatterns = [
    path("", views.HomeView.as_view(), name="inicio"),
]

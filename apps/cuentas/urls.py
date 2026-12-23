from django.urls import path

from apps.cuentas import views

app_name = "cuentas"

urlpatterns = [
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", views.LogoutView.as_view(), name="logout"),
    path("registro/", views.RegistroView.as_view(), name="registro"),
]

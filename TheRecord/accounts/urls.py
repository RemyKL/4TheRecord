from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .models import Account

urlpatterns = [
    path("register/", views.register_choice, name="register"),
    path("register/patient/", views.register, {"kind": Account.PATIENT}, name="register_patient"),
    path("register/caregiver/", views.register, {"kind": Account.CAREGIVER}, name="register_caregiver"),
    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="accounts/login.html",
            redirect_authenticated_user=True,
            extra_context={"active_page": "login"},
        ),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("caregivers/", views.caregivers, name="caregivers"),
    path("caregivers/<int:access_id>/revoke/", views.revoke_caregiver, name="revoke_caregiver"),
]

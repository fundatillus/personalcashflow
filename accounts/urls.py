from django.contrib.auth import views as auth
from django.urls import path, reverse_lazy

from .forms import LoginForm
from .views import SignUpView

urlpatterns = [
    path(
        "login/",
        auth.LoginView.as_view(authentication_form=LoginForm, redirect_authenticated_user=True),
        name="login",
    ),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path(
        "password/",
        auth.PasswordChangeView.as_view(
            template_name="registration/change_password.html",
            success_url=reverse_lazy("plans:list"),
        ),
        name="password_change",
    ),
    path("signup/", SignUpView.as_view(), name="signup"),
]

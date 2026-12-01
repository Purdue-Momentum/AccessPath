from django.urls import path

from . import views

urlpatterns = [
    path("auth/signup", views.signup_view, name="signup"),
    path("auth/login", views.login_view, name="login"),
    path("auth/logout", views.logout_view, name="logout"),
    path("auth/me", views.me_view, name="me"),
    path("onboarding", views.onboarding_view, name="onboarding"),
]

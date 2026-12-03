from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("users", views.UserViewSet, basename="user")

urlpatterns = [
    path("auth/login/", views.login),
    path("auth/me/", views.me),
    path("auth/change-password/", views.change_password),
    path("people/", views.people),
] + router.urls

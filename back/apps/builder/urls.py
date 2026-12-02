from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("pages", views.PageViewSet, basename="page")
router.register("fields", views.FieldViewSet, basename="field")

urlpatterns = [path("builder/schema/", views.schema)] + router.urls

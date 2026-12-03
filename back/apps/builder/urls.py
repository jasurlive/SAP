from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("pages", views.PageViewSet, basename="page")
router.register("fields", views.FieldViewSet, basename="field")
router.register("rules", views.RuleViewSet, basename="rule")
router.register("status-profiles", views.StatusProfileViewSet, basename="status-profile")
router.register("icons", views.IconAssetViewSet, basename="icon")

urlpatterns = [
    path("builder/schema/", views.schema),
    path("builder/check-expression/", views.check_expression),
    path("builder/templates/", views.templates),
    path("builder/templates/<slug:key>/install/", views.install_template),
] + router.urls

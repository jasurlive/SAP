from django.urls import path

from . import files, views

base = "pages/<slug:page_slug>/records/"

urlpatterns = [
    path(base, views.RecordListView.as_view()),
    path(base + "export/", views.RecordExportView.as_view()),
    path(base + "lookup/", views.RecordLookupView.as_view()),
    path(base + "preview/", views.RecordPreviewView.as_view()),
    path(base + "<int:pk>/", views.RecordDetailView.as_view()),
    path(base + "<int:pk>/transition/", views.RecordTransitionView.as_view()),
    path(base + "<int:pk>/history/", views.RecordHistoryView.as_view()),
    path(base + "<int:pk>/related/", views.RecordRelatedView.as_view()),
    path(base + "<int:pk>/children/", views.RecordChildrenView.as_view()),
    path("pages/<slug:page_slug>/files/", files.FileUploadView.as_view()),
    path("files/<uuid:pk>/", files.FileDownloadView.as_view()),
]

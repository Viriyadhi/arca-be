from django.urls import path

from .views import folder_detail_view, folders_view

app_name = "files"

urlpatterns = [
    path("folders/", folders_view, name="folder-list"),
    path("folder/<int:folder_id>/", folder_detail_view, name="folder-detail"),
]

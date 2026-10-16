from django.urls import path

from .views import (
    file_detail_view,
    file_download_view,
    files_view,
    folder_detail_view,
    folders_view,
)

app_name = "files"

urlpatterns = [
    path("folders/", folders_view, name="folder-list"),
    path("folder/<int:folder_id>/", folder_detail_view, name="folder-detail"),
    path("files/", files_view, name="file-list"),
    path(
        "files/<int:file_id>/",
        file_detail_view,
        name="file-detail",
    ),
    path(
        "files/<int:file_id>/download/",
        file_download_view,
        name="file-download",
    ),
]

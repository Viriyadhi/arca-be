from django.urls import path

from .views import (
    file_detail_view,
    file_download_view,
    file_restore_view,
    files_view,
    folder_detail_view,
    folders_view,
    selected_files_download_view,
)

app_name = "files"

urlpatterns = [
    path("folders/", folders_view, name="folder-list"),
    path("folders/<int:folder_id>/", folder_detail_view, name="folder-detail"),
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
    path(
        "files/<int:file_id>/restore/",
        file_restore_view,
        name="file-restore",
    ),
    path(
        "files/download/",
        selected_files_download_view,
        name="file-download-selected",
    ),
]

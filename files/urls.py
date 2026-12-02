from django.urls import path

from versions.views import file_version_download_view, file_versions_view

from .views import (
    file_content_view,
    file_detail_view,
    file_download_view,
    file_restore_view,
    files_view,
    folder_detail_view,
    folder_restore_view,
    folders_view,
    selected_files_download_view,
)

app_name = "files"

urlpatterns = [
    path("folders/", folders_view, name="folder-list"),
    path("folders/<int:folder_id>/", folder_detail_view, name="folder-detail"),
    path(
        "folders/<int:folder_id>/restore/", folder_restore_view, name="folder-restore"
    ),
    path("files/", files_view, name="file-list"),
    path(
        "files/<int:file_id>/",
        file_detail_view,
        name="file-detail",
    ),
    path(
        "files/<int:file_id>/versions/",
        file_versions_view,
        name="file-version-list",
    ),
    path(
        "files/<int:file_id>/versions/<int:version_id>/download/",
        file_version_download_view,
        name="file-version-download",
    ),
    path(
        "files/<int:file_id>/content/",
        file_content_view,
        name="file-content",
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

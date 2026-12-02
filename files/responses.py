from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError

from .models import File, Folder
from .services import get_folder_breadcrumbs


class ResponsePaths:
    """Display locations inside one user's storage, without reading disk paths."""

    def __init__(self, owner: AbstractBaseUser | AnonymousUser):
        self.owner = owner
        self.folder_paths: dict[int | None, str] = {None: "/"}

    @staticmethod
    def _join(parent_path: str, name: object) -> str:
        if (
            not isinstance(name, str)
            or not name.strip()
            or name in {".", ".."}
            or any(character in name for character in ("/", "\\", "\x00"))
        ):
            raise ValidationError({"folder_id": "This item's location is invalid."})
        return f"{parent_path.rstrip('/')}/{name}"

    def folder_path_for_id(self, folder_id: int | None) -> str:
        if folder_id is None:
            return "/"
        if folder_id not in self.folder_paths:
            path = "/"
            for ancestor in get_folder_breadcrumbs(self.owner, folder_id):
                path = self._join(path, ancestor["name"])
                self.folder_paths[int(ancestor["id"])] = path
        return self.folder_paths[folder_id]

    def folder_path(self, folder: Folder) -> str:
        if folder.owner_id != self.owner.pk:
            raise PermissionDenied("This folder does not belong to you.")
        path = self._join(self.folder_path_for_id(folder.parent_id), folder.name)
        self.folder_paths[folder.pk] = path
        return path

    def file_path(self, stored_file: File) -> str:
        if stored_file.owner_id != self.owner.pk:
            raise PermissionDenied("This file does not belong to you.")
        return self._join(
            self.folder_path_for_id(stored_file.folder_id), stored_file.name
        )

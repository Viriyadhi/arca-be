"""Download preparation shared by current-file and selected-ZIP views."""

import os
from contextlib import AbstractContextManager
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryFile
from typing import BinaryIO, cast
from zipfile import ZIP_STORED, ZipFile

from django.contrib.auth import get_user_model
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import transaction

from storage.capacity import ensure_available_space

from .models import File, Folder
from .services import (
    ensure_replacement_resolved,
    get_file,
    get_file_path,
    get_folder,
    get_folder_path,
    get_folder_subtree,
    get_user_storage_root,
)


def open_file_for_download(
    owner: AbstractBaseUser | AnonymousUser,
    file_id: int,
) -> tuple[Path, BinaryIO]:
    """Open stable current bytes; release the owner lock before streaming them."""
    get_user_storage_root(owner)

    contents: BinaryIO | None = None
    try:
        with cast(AbstractContextManager[None], transaction.atomic()):
            try:
                locked_owner = cast(
                    AbstractBaseUser,
                    get_user_model()
                    ._default_manager.select_for_update()
                    .get(pk=owner.pk),
                )
            except ObjectDoesNotExist:
                raise PermissionDenied("The account is unavailable.") from None

            stored_file = get_file(locked_owner, file_id)
            ensure_replacement_resolved(locked_owner, file_id)
            path = get_file_path(locked_owner, stored_file)
            contents = path.open("rb")
            if os.fstat(contents.fileno()).st_size != stored_file.size_bytes:
                raise ValueError("The primary file does not match its saved size.")

        opened = contents
        contents = None
        return path, opened
    finally:
        if contents is not None:
            contents.close()


def create_download_zip(
    owner: AbstractBaseUser | AnonymousUser,
    file_ids: list[int],
    folder_ids: list[int] | None = None,
) -> BinaryIO:
    get_user_storage_root(owner)
    if not file_ids and not folder_ids:
        raise ValidationError("Choose at least one file or folder to download.")
    archive_file: BinaryIO | None = None
    try:
        with cast(AbstractContextManager[None], transaction.atomic()):
            try:
                locked_owner = (
                    get_user_model()
                    ._default_manager.select_for_update()
                    .get(pk=owner.pk)
                )
            except ObjectDoesNotExist:
                raise PermissionDenied("The account is unavailable.") from None
            user_root = get_folder_path(locked_owner)
            selected_files = {
                file_id: get_file(locked_owner, file_id)
                for file_id in dict.fromkeys(file_ids)
            }
            selected_folders: dict[int, Folder] = {}
            for folder_id in dict.fromkeys(folder_ids or []):
                folder = get_folder(locked_owner, folder_id)
                selected_folders.update(
                    (item.pk, item) for item in get_folder_subtree(locked_owner, folder)
                )
            for item in File.objects.filter(
                owner_id=owner.pk,
                folder_id__in=selected_folders,
                deleted_at__isnull=True,
            ).order_by("pk"):
                selected_files[item.pk] = item
            ensure_available_space(
                user_root,
                sum(cast(int, item.size_bytes) for item in selected_files.values()),
            )
            archive_file = TemporaryFile(mode="w+b", dir=user_root)  # noqa: SIM115
            with ZipFile(archive_file, mode="w", compression=ZIP_STORED) as archive:
                for folder in selected_folders.values():
                    folder_path = get_folder_path(locked_owner, folder)
                    if not folder_path.is_dir():
                        raise FileNotFoundError(
                            "A selected folder is unavailable on storage."
                        )
                    archive.writestr(
                        folder_path.relative_to(user_root).as_posix() + "/", b""
                    )
                for stored_file in selected_files.values():
                    file_path, source = open_file_for_download(
                        locked_owner, stored_file.pk
                    )
                    with source:
                        ensure_available_space(
                            user_root, os.fstat(source.fileno()).st_size
                        )
                        archive_name = file_path.relative_to(user_root).as_posix()
                        with archive.open(
                            archive_name, mode="w", force_zip64=True
                        ) as destination:
                            copyfileobj(source, destination)
        archive_file.seek(0)
        return archive_file
    except Exception:
        if archive_file is not None:
            archive_file.close()
        raise

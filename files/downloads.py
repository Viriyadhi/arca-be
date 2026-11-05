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
from storage.services import recover_missing_file

from .services import get_file, get_file_path, get_folder_path, get_user_storage_root


def open_file_for_download(
    owner: AbstractBaseUser | AnonymousUser,
    file_id: int,
) -> tuple[Path, BinaryIO]:
    """Open stable current bytes; release the owner lock before streaming them."""
    get_user_storage_root(owner)

    for attempt in range(2):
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
                path = get_file_path(locked_owner, stored_file)
                contents = path.open("rb")

            opened = contents
            contents = None
            return path, opened
        except FileNotFoundError:
            if attempt == 1:
                raise

            try:
                recover_missing_file(owner, file_id)
            except (FileExistsError, ValidationError):
                # A concurrent recovery may have finished. Reload and open once.
                pass
        finally:
            if contents is not None:
                contents.close()

    raise OSError("The file could not be opened for download.")


def create_download_zip(
    owner: AbstractBaseUser | AnonymousUser,
    file_ids: list[int],
) -> BinaryIO:
    user_root = get_folder_path(owner)

    if not file_ids:
        raise ValidationError({"file_ids": "Choose at least one file to download."})

    selected_files = [get_file(owner, file_id) for file_id in dict.fromkeys(file_ids)]

    ensure_available_space(
        user_root,
        sum(cast(int, getattr(item, "size_bytes", None)) for item in selected_files),
    )
    archive_file = TemporaryFile(mode="w+b", dir=user_root)  # noqa: SIM115

    try:
        with ZipFile(
            archive_file,
            mode="w",
            compression=ZIP_STORED,
        ) as archive:
            for stored_file in selected_files:
                file_path, source = open_file_for_download(owner, stored_file.pk)
                with source:
                    ensure_available_space(user_root, os.fstat(source.fileno()).st_size)
                    archive_name = file_path.relative_to(user_root).as_posix()
                    with archive.open(
                        archive_name, mode="w", force_zip64=True
                    ) as destination:
                        copyfileobj(source, destination)

        archive_file.seek(0)
        return archive_file

    except Exception:
        archive_file.close()
        raise

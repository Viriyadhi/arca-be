import logging
import os
from contextlib import AbstractContextManager
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import cast

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import (
    ObjectDoesNotExist,
    PermissionDenied,
    ValidationError,
)
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.db.models import Q, QuerySet

from .models import File, Folder

logger = logging.getLogger(__name__)


def get_user_storage_root(
    owner: AbstractBaseUser | AnonymousUser,
) -> Path:
    if not owner.is_authenticated or not owner.is_active or owner.pk is None:
        raise PermissionDenied("An active authenticated user is required.")

    return Path(settings.PRIMARY_STORAGE_PATH) / f"user-{owner.pk}"


def get_folder_path(
    owner: AbstractBaseUser | AnonymousUser,
    folder: Folder | None = None,
) -> Path:
    root = get_user_storage_root(owner)
    names: list[str] = []
    visited: set[int] = set()
    current = folder

    while current is not None:
        if current.owner_id != owner.pk:
            raise PermissionDenied("This folder does not belong to you.")

        if current.pk is None or current.pk in visited:
            raise ValidationError("Folder hierarchy is invalid.")

        visited.add(current.pk)
        name = cast(str, current.name) or ""

        if (
            not name.strip()
            or name in {".", ".."}
            or any(char in name for char in ("/", "\\", "\x00"))
        ):
            raise ValidationError("Stored folder name is invalid.")

        names.append(name)

        try:
            current = cast("Folder | None", current.parent)
        except ObjectDoesNotExist:
            raise ValidationError("Folder hierarchy is invalid.") from None

    path = root

    if path.is_symlink():
        raise ValidationError("User storage root cannot be a symbolic link.")

    for name in reversed(names):
        path = path / name

        if path.is_symlink():
            raise ValidationError("Folder paths cannot contain symbolic links.")

    return path


def get_file_path(
    owner: AbstractBaseUser | AnonymousUser,
    stored_file: File,
) -> Path:
    get_user_storage_root(owner)

    if stored_file.owner_id != owner.pk:
        raise PermissionDenied("File not found in your storage.")

    file_name = cast(str, stored_file.name) or ""

    if (
        not file_name.strip()
        or file_name in {".", ".."}
        or any(char in file_name for char in ("/", "\\", "\x00"))
    ):
        raise ValidationError({"name": "The stored file name is invalid."})

    try:
        containing_folder = cast(
            "Folder | None",
            stored_file.folder,
        )
    except ObjectDoesNotExist:
        raise ValidationError(
            {"folder": "The file's folder no longer exists."}
        ) from None

    folder_path = get_folder_path(owner, containing_folder)
    file_path = folder_path / file_name

    if file_path.is_symlink():
        raise ValidationError("The file path cannot be a symbolic link.")

    return file_path


def get_folder(
    owner: AbstractBaseUser | AnonymousUser,
    folder_id: int,
) -> Folder:
    get_user_storage_root(owner)

    try:
        folder = Folder.objects.get(
            pk=folder_id,
            owner_id=owner.pk,
        )

    except ObjectDoesNotExist:
        raise ValidationError(
            {"folder_id": "Folder not found in your storage."}
        ) from None
    return folder


def list_folders(
    owner: AbstractBaseUser | AnonymousUser,
    parent_id: int | None = None,
) -> QuerySet:
    get_user_storage_root(owner)

    if parent_id is not None:
        parent_exists = Folder.objects.filter(
            pk=parent_id,
            owner_id=owner.pk,
        ).exists()

        if not parent_exists:
            raise ValidationError({"parent_id": "Folder not found in your storage."})

    return Folder.objects.filter(
        owner_id=owner.pk,
        parent_id=parent_id,
    ).order_by("name")


def get_folder_breadcrumbs(
    owner: AbstractBaseUser | AnonymousUser,
    folder_id: int,
) -> list[dict[str, int | str]]:
    breadcrumbs: list[dict[str, int | str]] = []
    visited_folder_ids: set[int] = set()

    current_folder = get_folder(owner, folder_id)

    while True:
        if current_folder.pk in visited_folder_ids:
            raise ValidationError({"folder_id": "This folder's location is invalid."})

        visited_folder_ids.add(current_folder.pk)

        breadcrumbs.append(
            {
                "id": current_folder.pk,
                "name": cast(str, current_folder.name),
            }
        )

        if current_folder.parent_id is None:
            break

        current_folder = get_folder(
            owner,
            current_folder.parent_id,
        )

    breadcrumbs.reverse()
    return breadcrumbs


def _cleanup_failed_creation(
    owner: AbstractBaseUser,
    folder: Folder,
    name: str,
) -> None:
    with cast(
        AbstractContextManager[None],
        transaction.atomic(durable=True),
    ):
        get_user_model()._default_manager.select_for_update().get(pk=owner.pk)

        matching_records = Folder.objects.filter(
            Q(pk=folder.pk)
            | Q(
                owner_id=owner.pk,
                parent_id=folder.parent_id,
                name=name,
            )
        )

        if matching_records.exists():
            return

        parent = None

        if folder.parent_id is not None:
            parent = Folder.objects.get(
                pk=folder.parent_id,
                owner_id=owner.pk,
            )

        path = get_folder_path(owner, parent) / name
        path.rmdir()


def create_folder(
    owner: AbstractBaseUser | AnonymousUser,
    name: str,
    parent: Folder | None = None,
) -> Folder:
    get_user_storage_root(owner)

    owner_manager = get_user_model()._default_manager
    locked_owner: AbstractBaseUser | None = None
    folder: Folder | None = None
    folder_name = name
    directory_created = False

    try:
        with cast(
            AbstractContextManager[None],
            transaction.atomic(durable=True),
        ):
            try:
                locked_owner = cast(
                    AbstractBaseUser,
                    owner_manager.select_for_update().get(pk=owner.pk),
                )
            except ObjectDoesNotExist:
                raise PermissionDenied("The account is unavailable.") from None

            root = get_user_storage_root(locked_owner)

            if parent is not None:
                try:
                    parent = Folder.objects.select_for_update().get(
                        pk=parent.pk,
                        owner_id=locked_owner.pk,
                    )
                except ObjectDoesNotExist:
                    raise ValidationError(
                        {"parent": ("Choose an existing folder you own.")}
                    ) from None

            folder = Folder(
                owner=locked_owner,
                name=name,
                parent=parent,
            )
            folder.full_clean()
            folder_name = cast(str, folder.name)

            if not root.parent.is_dir():
                raise ValidationError("Primary storage directory is unavailable.")

            root.mkdir(mode=0o700, exist_ok=True)
            parent_path = get_folder_path(locked_owner, parent)

            if not parent_path.is_dir():
                raise ValidationError(
                    {"parent": ("The parent directory is missing from storage.")}
                )

            target = parent_path / folder_name
            folder.save()

            try:
                target.mkdir(mode=0o700)
            except FileExistsError:
                raise ValidationError(
                    {"name": ("A file or folder already uses this name.")}
                ) from None

            directory_created = True
            return folder

    except Exception:
        if directory_created and folder is not None and locked_owner is not None:
            try:
                _cleanup_failed_creation(
                    locked_owner,
                    folder,
                    folder_name,
                )
            except FileNotFoundError:
                pass
            except Exception:
                logger.exception(
                    "Folder cleanup could not complete; review storage state."
                )

        raise


def get_file(
    owner: AbstractBaseUser | AnonymousUser,
    file_id: int,
) -> File:
    get_user_storage_root(owner)

    try:
        stored_file = File.objects.get(
            pk=file_id,
            owner_id=owner.pk,
        )
    except ObjectDoesNotExist:
        raise ValidationError({"file_id": "File not found in your storage."}) from None

    return stored_file


def list_files(
    owner: AbstractBaseUser | AnonymousUser,
    folder_id: int | None = None,
) -> QuerySet:
    get_user_storage_root(owner)

    if folder_id is not None:
        get_folder(owner, folder_id)

    return File.objects.filter(
        owner_id=owner.pk,
        folder_id=folder_id,
    ).order_by("name")


def _stage_uploaded_file(
    owner: AbstractBaseUser | AnonymousUser,
    uploaded_file: UploadedFile,
) -> tuple[Path, int, str]:
    user_root = get_folder_path(owner)

    if not user_root.parent.is_dir():
        raise ValidationError("Primary storage directory is unavailable.")

    user_root.mkdir(mode=0o700, exist_ok=True)

    checksum = sha256()
    size_bytes = 0
    temporary_path: Path | None = None

    try:
        with NamedTemporaryFile(
            mode="wb",
            dir=user_root,
            prefix=".arca-upload-",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)

            for chunk in uploaded_file.chunks():
                temporary_file.write(chunk)
                checksum.update(chunk)
                size_bytes += len(chunk)

        return temporary_path, size_bytes, checksum.hexdigest()

    except Exception:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                logger.exception("Could not remove an incomplete upload.")

        raise


def _choose_upload_name(
    owner: AbstractBaseUser | AnonymousUser,
    name: str,
    folder: Folder | None = None,
    keep_both: bool = False,
) -> str:
    folder_path = get_folder_path(owner, folder)

    if (
        not name.strip()
        or name in {".", ".."}
        or len(name) > 255
        or any(char in name for char in ("/", "\\", "\x00"))
    ):
        raise ValidationError({"name": "Enter a valid filename without folder paths."})

    original_name = Path(name)
    stem = original_name.stem
    extension = original_name.suffix

    candidate_name = name
    copy_number = 1

    while True:
        file_exists = File.objects.filter(
            owner_id=owner.pk,
            folder_id=folder.pk if folder is not None else None,
            name=candidate_name,
        ).exists()

        folder_exists = Folder.objects.filter(
            owner_id=owner.pk,
            parent_id=folder.pk if folder is not None else None,
            name=candidate_name,
        ).exists()

        candidate_path = folder_path / candidate_name
        path_exists = candidate_path.exists() or candidate_path.is_symlink()

        if not (file_exists or folder_exists or path_exists):
            return candidate_name

        if not keep_both:
            raise ValidationError({"name": "A file or folder already uses this name."})

        copy_suffix = f" ({copy_number})"
        available_length = 255 - len(extension) - len(copy_suffix)

        if available_length < 1:
            raise ValidationError(
                {"name": "The filename is too long to create another copy."}
            )

        candidate_name = f"{stem[:available_length]}{copy_suffix}{extension}"
        copy_number += 1


def _cleanup_failed_upload(
    owner: AbstractBaseUser,
    stored_file: File,
) -> None:
    with cast(
        AbstractContextManager[None],
        transaction.atomic(durable=True),
    ):
        get_user_model()._default_manager.select_for_update().get(pk=owner.pk)

        matching_record_exists = File.objects.filter(
            Q(pk=stored_file.pk)
            | Q(
                owner_id=owner.pk,
                folder_id=stored_file.folder_id,
                name=stored_file.name,
            )
        ).exists()

        if matching_record_exists:
            return

        containing_folder = None

        if stored_file.folder_id is not None:
            containing_folder = Folder.objects.get(
                pk=stored_file.folder_id,
                owner_id=owner.pk,
            )

        folder_path = get_folder_path(owner, containing_folder)
        file_path = folder_path / cast(str, stored_file.name)
        file_path.unlink(missing_ok=True)


def upload_file(
    owner: AbstractBaseUser | AnonymousUser,
    uploaded_file: UploadedFile,
    folder: Folder | None = None,
    keep_both: bool = False,
) -> File:
    get_user_storage_root(owner)

    uploaded_name = uploaded_file.name

    if not isinstance(uploaded_name, str):
        raise ValidationError({"name": "The uploaded file needs a filename."})

    temporary_path, size_bytes, file_sha256 = _stage_uploaded_file(
        owner,
        uploaded_file,
    )

    locked_owner: AbstractBaseUser | None = None
    stored_file: File | None = None
    file_created = False

    try:
        with cast(
            AbstractContextManager[None],
            transaction.atomic(durable=True),
        ):
            try:
                locked_owner = cast(
                    AbstractBaseUser,
                    get_user_model()
                    ._default_manager.select_for_update()
                    .get(pk=owner.pk),
                )
            except ObjectDoesNotExist:
                raise PermissionDenied("The account is unavailable.") from None

            get_user_storage_root(locked_owner)

            if folder is not None:
                try:
                    folder = Folder.objects.select_for_update().get(
                        pk=folder.pk,
                        owner_id=locked_owner.pk,
                    )
                except ObjectDoesNotExist:
                    raise ValidationError(
                        {"folder_id": "Folder not found in your storage."}
                    ) from None

            folder_path = get_folder_path(locked_owner, folder)

            if not folder_path.is_dir():
                raise ValidationError(
                    {"folder_id": "The destination folder is missing from storage."}
                )

            chosen_name = _choose_upload_name(
                owner=locked_owner,
                name=uploaded_name,
                folder=folder,
                keep_both=keep_both,
            )

            stored_file = File(
                owner=locked_owner,
                folder=folder,
                name=chosen_name,
                size_bytes=size_bytes,
                sha256=file_sha256,
            )
            stored_file.full_clean()

            final_path = get_file_path(locked_owner, stored_file)
            stored_file.save()

            try:
                os.link(temporary_path, final_path)
            except FileExistsError:
                raise ValidationError(
                    {"name": "A file or folder already uses this name."}
                ) from None

            file_created = True
            return stored_file

    except Exception:
        if file_created and stored_file is not None and locked_owner is not None:
            try:
                _cleanup_failed_upload(locked_owner, stored_file)
            except Exception:
                logger.exception("Could not clean up a failed upload.")

        raise

    finally:
        try:
            temporary_path.unlink(missing_ok=True)
        except OSError:
            logger.exception("Could not remove the temporary upload file.")

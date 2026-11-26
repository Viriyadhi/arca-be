import ctypes
import errno
import logging
import os
import stat
import sys
from contextlib import AbstractContextManager
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import NamedTemporaryFile, mkdtemp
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
from django.db.models import OuterRef, Q, QuerySet, Subquery
from django.db.models.functions import Lower
from django.utils import timezone

from quotas.services import ensure_user_quota_available
from storage.capacity import SpaceCheckedWriter, ensure_available_space
from versions.models import FileVersion
from versions.service import (
    create_initial_version,
    prepare_replacement_delta,
    record_replacement_version,
)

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
    *,
    include_deleted: bool = False,
) -> Path:
    root = get_user_storage_root(owner)
    names: list[str] = []
    visited: set[int] = set()
    current = folder

    while current is not None:
        if current.owner_id != owner.pk:
            raise PermissionDenied("This folder does not belong to you.")

        if current.deleted_at is not None and not include_deleted:
            raise ValidationError({"folder_id": "Folder not found in your storage."})

        if current.pk is None or current.pk in visited:
            raise ValidationError("Folder hierarchy is invalid.")

        visited.add(current.pk)
        name = cast(str, getattr(current, "name", None)) or ""

        if (
            not name.strip()
            or name in {".", ".."}
            or any(char in name for char in ("/", "\\", "\x00"))
        ):
            raise ValidationError("Stored folder name is invalid.")

        names.append(name)

        try:
            current = cast("Folder | None", getattr(current, "parent", None))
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

    file_name = cast(str, getattr(stored_file, "name", None)) or ""

    if (
        not file_name.strip()
        or file_name in {".", ".."}
        or any(char in file_name for char in ("/", "\\", "\x00"))
    ):
        raise ValidationError({"name": "The stored file name is invalid."})

    try:
        containing_folder = cast(
            "Folder | None",
            getattr(stored_file, "folder", None),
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


def get_deleted_file_path(
    owner: AbstractBaseUser | AnonymousUser,
    stored_file: File,
) -> Path:
    get_user_storage_root(owner)

    if stored_file.owner_id != owner.pk:
        raise PermissionDenied("File not found in your storage.")

    if stored_file.pk is None:
        raise ValidationError("The file must be saved before deletion.")

    deleted_root = Path(settings.PRIMARY_STORAGE_PATH) / ".deleted"
    user_deleted_root = deleted_root / f"user-{owner.pk}"
    deleted_file_path = user_deleted_root / f"file-{stored_file.pk}"

    for path in (deleted_root, user_deleted_root, deleted_file_path):
        if path.is_symlink():
            raise ValidationError("Deleted-file storage cannot contain symbolic links.")

    return deleted_file_path


def get_folder(
    owner: AbstractBaseUser | AnonymousUser,
    folder_id: int,
) -> Folder:
    get_user_storage_root(owner)

    try:
        folder = Folder.objects.get(
            pk=folder_id,
            owner_id=owner.pk,
            deleted_at__isnull=True,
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
        get_folder(owner, parent_id)

    return Folder.objects.filter(
        owner_id=owner.pk,
        parent_id=parent_id,
        deleted_at__isnull=True,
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
                "name": cast(str, getattr(current_folder, "name", None)),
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
                deleted_at__isnull=True,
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
                        deleted_at__isnull=True,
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
            folder_name = cast(str, getattr(folder, "name", None))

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


def _rename_directory(source: Path, destination: Path) -> None:
    """Move a directory atomically without replacing even an empty destination."""
    if os.name == "nt":
        os.rename(source, destination)
        return
    if not sys.platform.startswith("linux"):
        raise OSError(errno.ENOTSUP, "Safe directory moves are unavailable.")

    library = ctypes.CDLL(None, use_errno=True)
    try:
        rename = library.renameat2
    except AttributeError:
        raise OSError(errno.ENOTSUP, "Safe directory moves are unavailable.") from None
    rename.argtypes = [
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_uint,
    ]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(source), -100, os.fsencode(destination), 1) != 0:
        error_number = ctypes.get_errno()
        raise OSError(error_number, os.strerror(error_number), str(destination))


def get_deleted_folder_path(
    owner: AbstractBaseUser | AnonymousUser, folder: Folder
) -> Path:
    get_user_storage_root(owner)
    if folder.owner_id != owner.pk or folder.pk is None:
        raise PermissionDenied("Folder not found in your storage.")
    root = Path(settings.PRIMARY_STORAGE_PATH) / ".deleted-folders"
    user_root = root / f"user-{owner.pk}"
    retained_path = user_root / f"folder-{folder.pk}"
    if any(path.is_symlink() for path in (root, user_root, retained_path)):
        raise ValidationError("Deleted-folder storage cannot contain symbolic links.")
    return retained_path


def _get_current_file_storage_path(owner: AbstractBaseUser, stored_file: File) -> Path:
    if stored_file.deleted_at is None:
        return get_file_path(owner, stored_file)
    if stored_file.deleted_with_id is None:
        return get_deleted_file_path(owner, stored_file)

    root = cast(Folder, stored_file.deleted_with)
    if root.deleted_at is None or root.deleted_with_id != root.pk:
        raise ValidationError("The file's deletion group is invalid.")
    containing_folder = stored_file.folder
    if containing_folder is None:
        raise ValidationError("The file's deletion group is invalid.")
    original_root = get_folder_path(owner, root, include_deleted=True)
    original_parent = get_folder_path(owner, containing_folder, include_deleted=True)
    try:
        relative_parent = original_parent.relative_to(original_root)
    except ValueError:
        raise ValidationError("The file's deletion group is invalid.") from None

    name = stored_file.name
    if (
        not name.strip()
        or name in {".", ".."}
        or any(character in name for character in ("/", "\\", "\x00"))
    ):
        raise ValidationError("The stored file name is invalid.")
    retained_path = get_deleted_folder_path(owner, root)
    for component in (*relative_parent.parts, name):
        retained_path /= component
        if retained_path.is_symlink():
            raise ValidationError("Retained file paths cannot contain symbolic links.")
    return retained_path


def _restore_directory_after_failure(
    owner: AbstractBaseUser,
    folder_id: int,
    old_path: Path,
    new_path: Path,
    source_stat: os.stat_result,
) -> None:
    with cast(AbstractContextManager[None], transaction.atomic(durable=True)):
        get_user_model()._default_manager.select_for_update().get(pk=owner.pk)
        folder = Folder.objects.get(pk=folder_id, owner_id=owner.pk)
        if folder.deleted_at is None:
            expected_path = get_folder_path(owner, folder)
        elif folder.deleted_with_id == folder.pk:
            expected_path = get_deleted_folder_path(owner, folder)
        else:
            raise ValidationError("The folder's deletion group is invalid.")
        if expected_path == new_path:
            return
        if expected_path != old_path:
            raise ValidationError("The folder location changed during cleanup.")
        moved_stat = new_path.lstat()
        if (moved_stat.st_dev, moved_stat.st_ino) != (
            source_stat.st_dev,
            source_stat.st_ino,
        ):
            raise ValidationError("The moved directory changed during cleanup.")
        _rename_directory(new_path, old_path)


def _update_folder(
    owner: AbstractBaseUser | AnonymousUser,
    folder_id: int,
    *,
    new_name: str | None = None,
    parent_id: int | None = None,
) -> Folder:
    get_user_storage_root(owner)
    old_path: Path | None = None
    new_path: Path | None = None
    source_stat: os.stat_result | None = None
    moved = False
    locked_owner: AbstractBaseUser | None = None
    try:
        with cast(AbstractContextManager[None], transaction.atomic(durable=True)):
            locked_owner = cast(
                AbstractBaseUser,
                get_user_model()._default_manager.select_for_update().get(pk=owner.pk),
            )
            get_user_storage_root(locked_owner)
            folder = get_folder(locked_owner, folder_id)
            old_path = get_folder_path(locked_owner, folder)
            if new_name is not None:
                if folder.name == new_name:
                    return folder
                folder.name = new_name
                field = "name"
            else:
                parent = (
                    get_folder(locked_owner, parent_id)
                    if parent_id is not None
                    else None
                )
                if folder.parent_id == parent_id:
                    return folder
                folder.parent = parent
                field = "parent"
            folder.full_clean()
            new_path = get_folder_path(locked_owner, folder)
            if not old_path.is_dir() or not new_path.parent.is_dir():
                raise FileNotFoundError(
                    "The folder or destination is unavailable on storage."
                )
            source_stat = old_path.lstat()
            try:
                _rename_directory(old_path, new_path)
            except FileExistsError:
                raise ValidationError(
                    "A file or folder already uses the destination name."
                ) from None
            moved = True
            try:
                folder.save(update_fields=[field])
            except Exception:
                try:
                    _rename_directory(new_path, old_path)
                    moved = False
                except Exception:
                    logger.exception(
                        "Folder move could not be reversed before rollback."
                    )
                raise
        return folder
    except Exception:
        if (
            moved
            and locked_owner is not None
            and old_path is not None
            and new_path is not None
            and source_stat is not None
        ):
            try:
                _restore_directory_after_failure(
                    locked_owner, folder_id, old_path, new_path, source_stat
                )
            except Exception:
                logger.exception(
                    "Folder move cleanup could not complete; review storage state."
                )
        raise


def rename_folder(
    owner: AbstractBaseUser | AnonymousUser, folder_id: int, new_name: str
) -> Folder:
    return _update_folder(owner, folder_id, new_name=new_name)


def move_folder(
    owner: AbstractBaseUser | AnonymousUser, folder_id: int, parent_id: int | None
) -> Folder:
    return _update_folder(owner, folder_id, parent_id=parent_id)


def get_folder_subtree(
    owner: AbstractBaseUser | AnonymousUser, folder: Folder
) -> list[Folder]:
    folders = [get_folder(owner, folder.pk)]
    visited = {folder.pk}
    current_ids = [folder.pk]
    while current_ids:
        children = list(
            Folder.objects.filter(
                owner_id=owner.pk, parent_id__in=current_ids, deleted_at__isnull=True
            ).order_by("pk")
        )
        current_ids = []
        for child in children:
            if child.pk in visited:
                raise ValidationError("Folder hierarchy is invalid.")
            visited.add(child.pk)
            folders.append(child)
            current_ids.append(child.pk)
    return folders


def _check_folder_tree(
    owner: AbstractBaseUser,
    root: Folder,
    folders: list[Folder],
    files: list[File],
    stored_root: Path,
    *,
    verify_contents: bool = False,
) -> None:
    original_root = get_folder_path(owner, root, include_deleted=True)
    expected: dict[Path, File | None] = {}
    for folder in folders:
        relative_path = get_folder_path(
            owner, folder, include_deleted=True
        ).relative_to(original_root)
        expected[relative_path] = None
    for stored_file in files:
        parent = cast(Folder, stored_file.folder)
        relative_path = get_folder_path(
            owner, parent, include_deleted=True
        ).relative_to(original_root) / str(stored_file.name)
        expected[relative_path] = stored_file
    pending = [stored_root]
    seen: set[Path] = set()
    while pending:
        path = pending.pop()
        relative_path = path.relative_to(stored_root)
        path_stat = path.lstat()
        if relative_path not in expected or stat.S_ISLNK(path_stat.st_mode):
            raise ValidationError(
                "The folder contains unmanaged content or symbolic links."
            )
        item = expected[relative_path]
        if item is None:
            if not stat.S_ISDIR(path_stat.st_mode):
                raise ValidationError("A folder directory is unavailable on storage.")
            pending.extend(path.iterdir())
        else:
            if not stat.S_ISREG(path_stat.st_mode):
                raise ValidationError("A file is unavailable on storage.")
            if verify_contents:
                with path.open("rb") as contents:
                    if (
                        path_stat.st_size != item.size_bytes
                        or file_digest(contents, "sha256").hexdigest() != item.sha256
                    ):
                        raise ValidationError(
                            "Retained file contents do not match their saved checksum."
                        )
        seen.add(relative_path)
    if seen != set(expected):
        raise FileNotFoundError("A folder or file is missing from storage.")


def delete_folder(owner: AbstractBaseUser | AnonymousUser, folder_id: int) -> Folder:
    get_user_storage_root(owner)
    moved = False
    old_path: Path | None = None
    new_path: Path | None = None
    source_stat: os.stat_result | None = None
    locked_owner: AbstractBaseUser | None = None
    try:
        with cast(AbstractContextManager[None], transaction.atomic(durable=True)):
            locked_owner = cast(
                AbstractBaseUser,
                get_user_model()._default_manager.select_for_update().get(pk=owner.pk),
            )
            get_user_storage_root(locked_owner)
            root = get_folder(locked_owner, folder_id)
            folders = get_folder_subtree(locked_owner, root)
            folder_ids = [folder.pk for folder in folders]
            files = list(
                File.objects.filter(
                    owner_id=owner.pk, folder_id__in=folder_ids, deleted_at__isnull=True
                )
            )
            old_path = get_folder_path(locked_owner, root)
            _check_folder_tree(locked_owner, root, folders, files, old_path)
            new_path = get_deleted_folder_path(locked_owner, root)
            new_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            source_stat = old_path.lstat()
            try:
                _rename_directory(old_path, new_path)
            except FileExistsError:
                raise ValidationError(
                    "Retained folder storage is already occupied."
                ) from None
            moved = True
            deleted_at = timezone.now()
            try:
                Folder.objects.filter(pk__in=folder_ids).update(
                    deleted_at=deleted_at, deleted_with=root
                )
                File.objects.filter(pk__in=[item.pk for item in files]).update(
                    deleted_at=deleted_at, deleted_with=root, updated_at=deleted_at
                )
            except Exception:
                try:
                    _rename_directory(new_path, old_path)
                    moved = False
                except Exception:
                    logger.exception(
                        "Folder deletion could not be reversed before rollback."
                    )
                raise
            root.deleted_at = deleted_at
            root.deleted_with = root
        return root
    except Exception:
        if (
            moved
            and locked_owner is not None
            and old_path is not None
            and new_path is not None
            and source_stat is not None
        ):
            try:
                _restore_directory_after_failure(
                    locked_owner, folder_id, old_path, new_path, source_stat
                )
            except Exception:
                logger.exception(
                    "Folder deletion cleanup could not complete; review storage state."
                )
        raise


def restore_folder(owner: AbstractBaseUser | AnonymousUser, folder_id: int) -> Folder:
    get_user_storage_root(owner)
    moved = False
    old_path: Path | None = None
    new_path: Path | None = None
    source_stat: os.stat_result | None = None
    locked_owner: AbstractBaseUser | None = None
    try:
        with cast(AbstractContextManager[None], transaction.atomic(durable=True)):
            locked_owner = cast(
                AbstractBaseUser,
                get_user_model()._default_manager.select_for_update().get(pk=owner.pk),
            )
            get_user_storage_root(locked_owner)
            try:
                root = Folder.objects.get(
                    pk=folder_id, owner_id=owner.pk, deleted_at__isnull=False
                )
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"folder_id": "Deleted folder not found in your storage."}
                ) from None
            if root.deleted_with_id != root.pk:
                raise ValidationError(
                    "Restore the selected deletion group's root folder."
                )
            folders = list(Folder.objects.filter(deleted_with=root))
            files = list(File.objects.filter(deleted_with=root))
            folder_ids = {folder.pk for folder in folders}
            if root.pk not in folder_ids or any(
                folder.owner_id != owner.pk
                or folder.deleted_at is None
                or (folder.pk != root.pk and folder.parent_id not in folder_ids)
                for folder in folders
            ):
                raise ValidationError("The retained folder hierarchy is invalid.")
            if any(
                item.owner_id != owner.pk
                or item.deleted_at is None
                or item.folder_id not in folder_ids
                for item in files
            ):
                raise ValidationError(
                    "The retained files cannot be restored as one group."
                )
            if any(item.has_been_restored for item in files):
                raise ValidationError(
                    "This folder cannot be restored because it contains a file "
                    "that has already been recovered once."
                )
            if root.parent_id is not None:
                try:
                    get_folder(locked_owner, root.parent_id)
                except ValidationError:
                    raise ValidationError(
                        "Restore the original parent folder first."
                    ) from None
            old_path = get_deleted_folder_path(locked_owner, root)
            _check_folder_tree(
                locked_owner, root, folders, files, old_path, verify_contents=True
            )
            root.deleted_at = None
            root.full_clean()
            new_path = get_folder_path(locked_owner, root)
            if not new_path.parent.is_dir():
                raise ValidationError(
                    "The original parent folder is unavailable on storage."
                )
            source_stat = old_path.lstat()
            try:
                _rename_directory(old_path, new_path)
            except FileExistsError:
                raise ValidationError(
                    "A file or folder already uses the original name."
                ) from None
            moved = True
            try:
                Folder.objects.filter(pk__in=folder_ids).update(
                    deleted_at=None, deleted_with=None
                )
                File.objects.filter(pk__in=[item.pk for item in files]).update(
                    deleted_at=None,
                    deleted_with=None,
                    has_been_restored=True,
                    updated_at=timezone.now(),
                )
            except Exception:
                try:
                    _rename_directory(new_path, old_path)
                    moved = False
                except Exception:
                    logger.exception(
                        "Folder restore could not be reversed before rollback."
                    )
                raise
            root.deleted_with = None
        return root
    except Exception:
        if (
            moved
            and locked_owner is not None
            and old_path is not None
            and new_path is not None
            and source_stat is not None
        ):
            try:
                _restore_directory_after_failure(
                    locked_owner, folder_id, old_path, new_path, source_stat
                )
            except Exception:
                logger.exception(
                    "Folder restore cleanup could not complete; review storage state."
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
            deleted_at__isnull=True,
        )
    except ObjectDoesNotExist:
        raise ValidationError({"file_id": "File not found in your storage."}) from None

    return stored_file


def get_file_details(
    owner: AbstractBaseUser | AnonymousUser,
    file_id: int,
) -> tuple[File, FileVersion]:
    get_user_storage_root(owner)

    current_version = (
        FileVersion.objects.select_related(
            "file__owner",
            "file__redundant_copy",
        )
        .filter(
            file_id=file_id,
            file__owner_id=owner.pk,
            file__deleted_at__isnull=True,
        )
        .order_by("-version_number")
        .first()
    )

    if current_version is None:
        get_file(owner, file_id)
        raise ValueError("Current version information is unavailable.")

    return cast(File, getattr(current_version, "file", None)), current_version


def list_files(
    owner: AbstractBaseUser | AnonymousUser,
    folder_id: int | None = None,
    search: str = "",
    ordering: str = "name",
    *,
    all_folders: bool = False,
) -> QuerySet:
    get_user_storage_root(owner)

    sort_fields = {
        "name": "name",
        "-name": "-name",
        "modified_at": "updated_at",
        "-modified_at": "-updated_at",
    }

    if ordering not in sort_fields:
        raise ValidationError(
            {"ordering": ("Choose name, -name, modified_at or -modified_at.")}
        )

    latest_version = FileVersion.objects.filter(
        file_id=OuterRef("pk"),
    ).order_by("-version_number")

    user_files = (
        File.objects.filter(
            owner_id=owner.pk,
            deleted_at__isnull=True,
        )
        .select_related("redundant_copy")
        .annotate(
            current_version_id=Subquery(latest_version.values("pk")[:1]),
        )
    )
    search_text = search.strip().lower()

    if search_text:
        user_files = user_files.alias(
            search_name=Lower("name"),
        ).filter(
            search_name__contains=search_text,
        )
    elif not all_folders:
        if folder_id is not None:
            get_folder(owner, folder_id)

        user_files = user_files.filter(folder_id=folder_id)

    return user_files.order_by(sort_fields[ordering], "pk")


def _stage_uploaded_file(
    owner: AbstractBaseUser | AnonymousUser,
    uploaded_file: UploadedFile,
) -> tuple[Path, int, str]:
    user_root = get_folder_path(owner)

    if not user_root.parent.is_dir():
        raise ValidationError("Primary storage directory is unavailable.")

    user_root.mkdir(mode=0o700, exist_ok=True)

    expected_size = cast(int, getattr(uploaded_file, "size", 0) or 0)
    ensure_available_space(user_root, expected_size)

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
            checked_output = SpaceCheckedWriter(temporary_file, user_root)

            for chunk in uploaded_file.chunks():
                checked_output.write(chunk)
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
            deleted_at__isnull=True,
        ).exists()

        folder_exists = Folder.objects.filter(
            owner_id=owner.pk,
            parent_id=folder.pk if folder is not None else None,
            name=candidate_name,
            deleted_at__isnull=True,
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
                deleted_at__isnull=True,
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
        file_path = folder_path / cast(str, getattr(stored_file, "name", None))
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
                        deleted_at__isnull=True,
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

            ensure_user_quota_available(locked_owner, size_bytes)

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
            create_initial_version(stored_file)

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


def _cleanup_file_replacement(
    owner: AbstractBaseUser,
    file_id: int,
    backup_directory: Path,
    new_version_id: int | None,
    relative_delta_path: str | None,
    new_file_stat: os.stat_result,
    file_replaced: bool,
) -> None:
    with cast(
        AbstractContextManager[None],
        transaction.atomic(durable=True),
    ):
        get_user_model()._default_manager.select_for_update().get(pk=owner.pk)

        replacement_saved = FileVersion.objects.filter(
            pk=new_version_id,
            file_id=file_id,
        ).exists()
        backup_path = backup_directory / "previous"

        if file_replaced and not replacement_saved:
            current_file = File.objects.get(pk=file_id, owner_id=owner.pk)
            current_path = _get_current_file_storage_path(owner, current_file)

            try:
                current_stat = current_path.lstat()
            except FileNotFoundError:
                current_stat = None

            if current_stat is not None and (
                current_stat.st_dev,
                current_stat.st_ino,
            ) != (new_file_stat.st_dev, new_file_stat.st_ino):
                raise OSError("File contents changed before replacement cleanup.")

            os.replace(backup_path, current_path)

        if relative_delta_path is not None:
            delta_is_used = FileVersion.objects.filter(
                delta_path=relative_delta_path,
            ).exists()
            if not delta_is_used:
                delta_path = Path(settings.VERSION_STORAGE_PATH) / relative_delta_path
                delta_path.unlink(missing_ok=True)

        backup_path.unlink(missing_ok=True)
        backup_directory.rmdir()


def replace_file(
    owner: AbstractBaseUser | AnonymousUser,
    file_id: int,
    uploaded_file: UploadedFile,
    *,
    compression_level: int = 3,
) -> File:
    get_file(owner, file_id)
    temporary_path, size_bytes, file_sha256 = _stage_uploaded_file(
        owner,
        uploaded_file,
    )

    locked_owner: AbstractBaseUser | None = None
    backup_directory: Path | None = None
    relative_delta_path: str | None = None
    new_version_id: int | None = None
    new_file_stat: os.stat_result | None = None
    file_replaced = False

    try:
        new_file_stat = temporary_path.stat()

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

            try:
                stored_file = File.objects.select_for_update().get(
                    pk=file_id,
                    owner_id=locked_owner.pk,
                    deleted_at__isnull=True,
                )
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"file_id": "File not found in your storage."}
                ) from None

            ensure_user_quota_available(locked_owner, size_bytes)

            current_path = get_file_path(locked_owner, stored_file)
            working_directory = get_user_storage_root(locked_owner)
            backup_directory = Path(
                mkdtemp(dir=working_directory, prefix=".arca-replace-")
            )
            os.link(current_path, backup_directory / "previous")

            current_version, relative_delta_path, delta_size, compressed_size = (
                prepare_replacement_delta(
                    stored_file,
                    temporary_path,
                    current_path,
                    working_directory=working_directory,
                    compression_level=compression_level,
                )
            )

            next_version = record_replacement_version(
                stored_file,
                current_version,
                size_bytes=size_bytes,
                file_sha256=file_sha256,
                relative_delta_path=relative_delta_path,
                delta_size=delta_size,
                compressed_size=compressed_size,
            )
            new_version_id = next_version.pk

            stored_file.size_bytes = size_bytes
            stored_file.sha256 = file_sha256
            stored_file.full_clean()
            stored_file.save(update_fields=["size_bytes", "sha256", "updated_at"])

            os.replace(temporary_path, current_path)
            file_replaced = True
            return stored_file

    finally:
        if (
            backup_directory is not None
            and locked_owner is not None
            and new_file_stat is not None
        ):
            try:
                _cleanup_file_replacement(
                    locked_owner,
                    file_id,
                    backup_directory,
                    new_version_id,
                    relative_delta_path,
                    new_file_stat,
                    file_replaced,
                )
            except Exception:
                logger.exception(
                    "File replacement cleanup could not complete; review storage state."
                )

        try:
            temporary_path.unlink(missing_ok=True)
        except OSError:
            logger.exception("Could not remove a temporary replacement upload.")


def _cleanup_file_rename(
    owner: AbstractBaseUser,
    folder_id: int | None,
    old_name: str,
    new_name: str,
    source_stat: os.stat_result,
) -> None:
    with cast(
        AbstractContextManager[None],
        transaction.atomic(durable=True),
    ):
        get_user_model()._default_manager.select_for_update().get(pk=owner.pk)

        containing_folder = None

        if folder_id is not None:
            containing_folder = Folder.objects.get(
                pk=folder_id,
                owner_id=owner.pk,
            )

        folder_path = get_folder_path(owner, containing_folder)

        for name in (old_name, new_name):
            file_exists = File.objects.filter(
                owner_id=owner.pk,
                folder_id=folder_id,
                name=name,
                deleted_at__isnull=True,
            ).exists()

            folder_exists = Folder.objects.filter(
                owner_id=owner.pk,
                parent_id=folder_id,
                name=name,
                deleted_at__isnull=True,
            ).exists()

            if file_exists or folder_exists:
                continue

            path = folder_path / name

            try:
                current_stat = path.lstat()
            except FileNotFoundError:
                continue

            if (current_stat.st_dev, current_stat.st_ino) == (
                source_stat.st_dev,
                source_stat.st_ino,
            ):
                path.unlink()


def rename_file(
    owner: AbstractBaseUser | AnonymousUser,
    file_id: int,
    new_name: str,
) -> File:
    get_user_storage_root(owner)

    locked_owner: AbstractBaseUser | None = None
    old_name: str | None = None
    folder_id: int | None = None
    source_stat: os.stat_result | None = None
    new_link_created = False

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

            try:
                stored_file = File.objects.select_for_update().get(
                    pk=file_id,
                    owner_id=locked_owner.pk,
                    deleted_at__isnull=True,
                )
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"file_id": "File not found in your storage."}
                ) from None

            old_name = cast(str, getattr(stored_file, "name", None))
            folder_id = stored_file.folder_id

            if new_name == old_name:
                return stored_file

            old_path = get_file_path(locked_owner, stored_file)

            stored_file.name = new_name
            stored_file.full_clean()

            new_path = get_file_path(locked_owner, stored_file)
            source_stat = old_path.stat()

            try:
                os.link(old_path, new_path)
            except FileExistsError:
                raise ValidationError(
                    {"name": "A file or folder already uses this name."}
                ) from None

            new_link_created = True
            stored_file.save(update_fields=["name", "updated_at"])
            return stored_file

    finally:
        if (
            new_link_created
            and locked_owner is not None
            and old_name is not None
            and source_stat is not None
        ):
            try:
                _cleanup_file_rename(
                    locked_owner,
                    folder_id,
                    old_name,
                    new_name,
                    source_stat,
                )
            except Exception:
                logger.exception(
                    "File rename cleanup could not complete; review storage state."
                )


def _cleanup_file_move(
    owner: AbstractBaseUser,
    old_folder_id: int | None,
    new_folder_id: int | None,
    file_name: str,
    source_stat: os.stat_result,
) -> None:
    with cast(
        AbstractContextManager[None],
        transaction.atomic(durable=True),
    ):
        get_user_model()._default_manager.select_for_update().get(pk=owner.pk)

        for folder_id in (old_folder_id, new_folder_id):
            file_exists = File.objects.filter(
                owner_id=owner.pk,
                folder_id=folder_id,
                name=file_name,
                deleted_at__isnull=True,
            ).exists()

            folder_exists = Folder.objects.filter(
                owner_id=owner.pk,
                parent_id=folder_id,
                name=file_name,
                deleted_at__isnull=True,
            ).exists()

            if file_exists or folder_exists:
                continue

            containing_folder = None

            if folder_id is not None:
                containing_folder = get_folder(owner, folder_id)

            file_path = get_folder_path(owner, containing_folder) / file_name

            try:
                current_stat = file_path.lstat()
            except FileNotFoundError:
                continue

            if (current_stat.st_dev, current_stat.st_ino) == (
                source_stat.st_dev,
                source_stat.st_ino,
            ):
                file_path.unlink()


def move_file(
    owner: AbstractBaseUser | AnonymousUser,
    file_id: int,
    folder_id: int | None,
) -> File:
    get_user_storage_root(owner)

    locked_owner: AbstractBaseUser | None = None
    old_folder_id: int | None = None
    file_name: str | None = None
    source_stat: os.stat_result | None = None
    new_link_created = False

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

            try:
                stored_file = File.objects.select_for_update().get(
                    pk=file_id,
                    owner_id=locked_owner.pk,
                    deleted_at__isnull=True,
                )
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"file_id": "File not found in your storage."}
                ) from None

            destination_folder = None

            if folder_id is not None:
                destination_folder = get_folder(
                    locked_owner,
                    folder_id,
                )

            old_folder_id = stored_file.folder_id

            if old_folder_id == folder_id:
                return stored_file

            file_name = cast(str, getattr(stored_file, "name", None))
            old_path = get_file_path(locked_owner, stored_file)

            destination_path = get_folder_path(
                locked_owner,
                destination_folder,
            )

            if not destination_path.is_dir():
                raise FileNotFoundError(
                    "The destination folder is unavailable on storage."
                )

            stored_file.folder = destination_folder
            stored_file.full_clean()

            new_path = get_file_path(locked_owner, stored_file)
            source_stat = old_path.stat()

            try:
                os.link(old_path, new_path)
            except FileExistsError:
                raise ValidationError(
                    {
                        "folder_id": (
                            "The destination already contains a file "
                            "or folder with this name."
                        )
                    }
                ) from None

            new_link_created = True
            stored_file.save(update_fields=["folder", "updated_at"])

            return stored_file
    finally:
        if (
            new_link_created
            and locked_owner is not None
            and file_name is not None
            and source_stat is not None
        ):
            try:
                _cleanup_file_move(
                    locked_owner,
                    old_folder_id,
                    folder_id,
                    file_name,
                    source_stat,
                )
            except Exception:
                logger.exception(
                    "File move cleanup could not complete; review storage state."
                )


def _cleanup_file_deletion(
    owner: AbstractBaseUser,
    file_id: int,
    original_path: Path,
    deleted_path: Path,
    source_stat: os.stat_result,
) -> None:
    with cast(
        AbstractContextManager[None],
        transaction.atomic(durable=True),
    ):
        get_user_model()._default_manager.select_for_update().get(pk=owner.pk)

        current_file = File.objects.filter(
            pk=file_id,
            owner_id=owner.pk,
        ).first()

        if current_file is None:
            return

        path_to_keep = _get_current_file_storage_path(owner, current_file)
        original_identity = (source_stat.st_dev, source_stat.st_ino)
        kept_stat = path_to_keep.lstat()
        if (kept_stat.st_dev, kept_stat.st_ino) != original_identity:
            return
        for path in (original_path, deleted_path):
            if path == path_to_keep:
                continue
            try:
                file_info = path.lstat()
            except FileNotFoundError:
                continue

            if (file_info.st_dev, file_info.st_ino) == original_identity:
                path.unlink()


def delete_file(
    owner: AbstractBaseUser | AnonymousUser,
    file_id: int,
) -> File:
    get_user_storage_root(owner)

    locked_owner: AbstractBaseUser | None = None
    original_path: Path | None = None
    deleted_path: Path | None = None
    source_stat: os.stat_result | None = None
    retained_link_created = False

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

            try:
                stored_file = File.objects.select_for_update().get(
                    pk=file_id,
                    owner_id=locked_owner.pk,
                    deleted_at__isnull=True,
                )
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"file_id": "File not found in your storage."}
                ) from None

            original_path = get_file_path(locked_owner, stored_file)
            source_stat = original_path.stat()

            deleted_path = get_deleted_file_path(locked_owner, stored_file)
            deleted_path.parent.mkdir(parents=True, exist_ok=True)

            os.link(original_path, deleted_path)
            retained_link_created = True

            stored_file.deleted_at = timezone.now()
            stored_file.save(update_fields=["deleted_at", "updated_at"])

            return stored_file
    finally:
        if (
            retained_link_created
            and locked_owner is not None
            and original_path is not None
            and deleted_path is not None
            and source_stat is not None
        ):
            try:
                _cleanup_file_deletion(
                    locked_owner,
                    file_id,
                    original_path,
                    deleted_path,
                    source_stat,
                )
            except Exception:
                logger.exception(
                    "File deletion cleanup could not complete; review storage state."
                )


def restore_file(
    owner: AbstractBaseUser | AnonymousUser,
    file_id: int,
) -> File:
    get_user_storage_root(owner)

    locked_owner: AbstractBaseUser | None = None
    original_path: Path | None = None
    deleted_path: Path | None = None
    source_stat: os.stat_result | None = None
    restored_link_created = False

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

            try:
                stored_file = File.objects.select_for_update().get(
                    pk=file_id,
                    owner_id=locked_owner.pk,
                    deleted_at__isnull=False,
                )
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"file_id": "Deleted file not found in your storage."}
                ) from None

            if stored_file.has_been_restored:
                raise ValidationError(
                    {"recovery": "This file has already been recovered once."}
                )

            if stored_file.deleted_with_id is not None:
                raise ValidationError(
                    {"recovery": "Restore this file through its folder deletion group."}
                )

            original_path = get_file_path(locked_owner, stored_file)
            deleted_path = get_deleted_file_path(locked_owner, stored_file)

            if not original_path.parent.is_dir():
                raise FileNotFoundError(
                    "The original folder is unavailable on storage."
                )

            with deleted_path.open("rb") as retained_file:
                source_stat = os.fstat(retained_file.fileno())
                if (
                    source_stat.st_size != stored_file.size_bytes
                    or file_digest(retained_file, "sha256").hexdigest()
                    != stored_file.sha256
                ):
                    raise ValueError(
                        "The retained file does not match its saved size and checksum."
                    )

            stored_file.deleted_at = None
            stored_file.has_been_restored = True
            stored_file.full_clean()

            try:
                os.link(deleted_path, original_path)
            except FileExistsError:
                raise ValidationError(
                    {"name": "A file or folder already uses the original name."}
                ) from None

            restored_link_created = True
            stored_file.save(
                update_fields=[
                    "deleted_at",
                    "has_been_restored",
                    "updated_at",
                ]
            )

            return stored_file
    finally:
        if (
            restored_link_created
            and locked_owner is not None
            and original_path is not None
            and deleted_path is not None
            and source_stat is not None
        ):
            try:
                _cleanup_file_deletion(
                    locked_owner,
                    file_id,
                    original_path,
                    deleted_path,
                    source_stat,
                )
            except Exception:
                logger.exception(
                    "File recovery cleanup could not complete; review storage state."
                )

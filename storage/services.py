import os
from contextlib import AbstractContextManager
from hashlib import file_digest
from pathlib import Path, PurePosixPath
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from typing import cast

import zstandard
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from files.models import File
from files.services import (
    ensure_replacement_resolved,
    get_file_details,
    get_file_path,
    get_user_storage_root,
)
from versions.models import FileVersion

from .capacity import ensure_available_space
from .compression import decompress_file
from .models import RedundantCopy
from .redundancy import RedundantCopyResult, create_redundant_copy


def get_redundant_copy_paths(stored_file: File) -> tuple[str, Path]:
    if stored_file.pk is None or stored_file.owner_id is None:
        raise ValidationError("Save the file before creating its redundant copy.")

    storage_root = Path(settings.REDUNDANCY_STORAGE_PATH).resolve()
    if not storage_root.is_dir():
        raise OSError("The redundant storage location is unavailable.")

    relative_path = (
        Path(f"user-{stored_file.owner_id}") / f"file-{stored_file.pk}" / "current.copy"
    )
    full_path = storage_root / relative_path

    for path in (full_path.parent.parent, full_path.parent, full_path):
        if path.is_symlink():
            raise ValidationError("Redundant-copy paths cannot contain symbolic links.")

    return relative_path.as_posix(), full_path


def record_verified_copy(
    file_version: FileVersion,
    *,
    relative_path: str,
    copy_result: RedundantCopyResult,
) -> RedundantCopy:
    if file_version.pk is None or file_version.file_id is None:
        raise ValidationError("Save the file version before recording its copy.")

    path = PurePosixPath(relative_path)
    if (
        not path.parts
        or path.is_absolute()
        or ".." in path.parts
        or "\\" in relative_path
        or "\x00" in relative_path
    ):
        raise ValidationError("Use a relative location inside redundant storage.")

    stored_file = cast("File", getattr(file_version, "file", None))

    with cast(AbstractContextManager[None], transaction.atomic()):
        get_user_model()._default_manager.select_for_update().get(
            pk=stored_file.owner_id,
        )

        current_version = (
            FileVersion.objects.filter(
                file_id=file_version.file_id,
                file__deleted_at__isnull=True,
            )
            .order_by("-version_number")
            .first()
        )

        if current_version is None or current_version.pk != file_version.pk:
            raise ValidationError(
                "The file changed or was deleted while its copy was being prepared."
            )

        if (
            copy_result.original_size != current_version.size_bytes
            or copy_result.sha256 != current_version.sha256
        ):
            raise ValidationError("The copy does not match this file version.")

        copy_record, _ = RedundantCopy.objects.update_or_create(
            file_id=file_version.file_id,
            defaults={
                "version_id": current_version.pk,
                "relative_path": path.as_posix(),
                "stored_size": copy_result.stored_size,
                "compression_algorithm": copy_result.compression_algorithm,
                "verification_status": "verified",
                "verified_at": timezone.now(),
            },
        )
        copy_record.full_clean()
        return copy_record


def protect_file(
    owner: AbstractBaseUser | AnonymousUser,
    file_id: int,
    *,
    compression_level: int = 3,
) -> RedundantCopy:
    get_user_storage_root(owner)

    with cast(AbstractContextManager[None], transaction.atomic(durable=True)):
        locked_owner = cast(
            AbstractBaseUser,
            get_user_model()._default_manager.select_for_update().get(pk=owner.pk),
        )
        stored_file, current_version = get_file_details(locked_owner, file_id)
        ensure_replacement_resolved(locked_owner, file_id)
        relative_path, _ = get_redundant_copy_paths(stored_file)

        pending_copy, _ = RedundantCopy.objects.update_or_create(
            file_id=file_id,
            defaults={
                "version_id": current_version.pk,
                "relative_path": relative_path,
                "stored_size": None,
                "compression_algorithm": None,
                "verification_status": "pending",
                "verified_at": None,
            },
        )
        pending_copy.full_clean()

    failure: Exception | None = None
    copy_record: RedundantCopy | None = None

    with cast(AbstractContextManager[None], transaction.atomic(durable=True)):
        locked_owner = cast(
            AbstractBaseUser,
            get_user_model()._default_manager.select_for_update().get(pk=owner.pk),
        )

        try:
            stored_file, checked_version = get_file_details(locked_owner, file_id)
            ensure_replacement_resolved(locked_owner, file_id)
            if checked_version.pk != current_version.pk:
                raise ValidationError(
                    "The file changed before its redundant copy could be created."
                )

            relative_path, copy_path = get_redundant_copy_paths(stored_file)
            copy_path.parent.parent.mkdir(mode=0o700, exist_ok=True)
            copy_path.parent.mkdir(mode=0o700, exist_ok=True)

            with TemporaryDirectory(
                dir=copy_path.parent,
                prefix=".arca-copy-",
            ) as temporary_directory:
                workspace = Path(temporary_directory)
                new_copy_path = workspace / "new.copy"

                copy_result = create_redundant_copy(
                    get_file_path(locked_owner, stored_file),
                    new_copy_path,
                    working_directory=workspace,
                    expected_sha256=cast(str, getattr(checked_version, "sha256", None)),
                    compression_level=compression_level,
                )

                new_copy_path.chmod(0o600)
                os.replace(new_copy_path, copy_path)
                copy_record = record_verified_copy(
                    checked_version,
                    relative_path=relative_path,
                    copy_result=copy_result,
                )

        except (
            OSError,
            ValueError,
            PermissionDenied,
            ValidationError,
            zstandard.ZstdError,
        ) as error:
            RedundantCopy.objects.filter(
                pk=pending_copy.pk,
                version_id=current_version.pk,
                verification_status="pending",
            ).update(
                verification_status="failed",
                verified_at=None,
            )
            failure = error

    if failure is not None:
        raise failure

    assert copy_record is not None
    return copy_record


def get_file_protection(
    stored_file: File,
    current_version_id: int | None,
) -> dict[str, object]:
    details: dict[str, object] = {
        "is_protected": False,
        "verification_status": "missing",
        "verified_at": None,
        "compression_algorithm": None,
        "stored_size_bytes": None,
        "saved_bytes": None,
        "compression_ratio": None,
    }

    copy_record = cast(
        "RedundantCopy | None",
        getattr(stored_file, "redundant_copy", None),
    )
    if (
        current_version_id is None
        or copy_record is None
        or copy_record.version_id != current_version_id
    ):
        return details

    status = cast(str, getattr(copy_record, "verification_status", None))
    details["verification_status"] = status
    if status != "verified":
        return details

    details["verification_status"] = "failed"
    stored_size = cast("int | None", getattr(copy_record, "stored_size", None))
    algorithm = cast("str | None", getattr(copy_record, "compression_algorithm", None))
    if (
        stored_size is None
        or stored_size < 0
        or copy_record.verified_at is None
        or algorithm not in (None, "zstd")
    ):
        return details

    try:
        relative_path, copy_path = get_redundant_copy_paths(stored_file)
        if copy_record.relative_path != relative_path:
            return details

        if not copy_path.is_file():
            details["verification_status"] = "missing"
            return details

        if copy_path.stat().st_size != stored_size:
            return details
    except FileNotFoundError:
        details["verification_status"] = "missing"
        return details
    except (OSError, ValidationError):
        details["verification_status"] = "unavailable"
        return details

    original_size = cast(int, getattr(stored_file, "size_bytes", None))
    if algorithm is None and stored_size != original_size:
        return details
    if algorithm == "zstd" and stored_size >= original_size:
        return details

    details.update(
        {
            "is_protected": True,
            "verification_status": "verified",
            "verified_at": copy_record.verified_at,
            "compression_algorithm": algorithm,
            "stored_size_bytes": stored_size,
            "saved_bytes": original_size - stored_size,
            "compression_ratio": (
                round(original_size / stored_size, 3) if stored_size else None
            ),
        }
    )
    return details


def recover_missing_file(
    owner: AbstractBaseUser | AnonymousUser,
    file_id: int,
) -> File:
    get_user_storage_root(owner)
    failure: Exception | None = None

    with cast(AbstractContextManager[None], transaction.atomic(durable=True)):
        locked_owner = cast(
            AbstractBaseUser,
            get_user_model()._default_manager.select_for_update().get(pk=owner.pk),
        )
        stored_file, current_version = get_file_details(locked_owner, file_id)
        ensure_replacement_resolved(locked_owner, file_id)
        primary_path = get_file_path(locked_owner, stored_file)

        if primary_path.exists():
            raise ValidationError("The file already exists on primary storage.")

        protection = get_file_protection(stored_file, current_version.pk)
        if not protection["is_protected"]:
            raise ValidationError("No verified backup is available for this version.")

        copy_record = cast(
            RedundantCopy,
            getattr(stored_file, "redundant_copy", None),
        )
        _, copy_path = get_redundant_copy_paths(stored_file)
        expected_size = cast(int, getattr(current_version, "size_bytes", None))

        try:
            ensure_available_space(primary_path.parent, expected_size)
            with TemporaryDirectory(
                dir=primary_path.parent,
                prefix=".arca-recover-",
            ) as temporary_directory:
                restored_path = Path(temporary_directory) / "restored"

                if copy_record.compression_algorithm == "zstd":
                    decompress_file(
                        copy_path,
                        restored_path,
                        expected_size=expected_size,
                    )
                else:
                    with (
                        copy_path.open("rb") as backup_file,
                        restored_path.open("xb") as restored_file,
                    ):
                        copyfileobj(backup_file, restored_file, length=1024 * 1024)

                with restored_path.open("rb") as restored_file:
                    checksum = file_digest(restored_file, "sha256").hexdigest()

                if (
                    restored_path.stat().st_size != expected_size
                    or checksum != current_version.sha256
                ):
                    raise ValueError(
                        "The recovered file does not match its saved size and checksum."
                    )

                restored_path.chmod(0o600)
                os.link(restored_path, primary_path)

        except (ValueError, zstandard.ZstdError) as error:
            RedundantCopy.objects.filter(
                pk=copy_record.pk,
                version_id=current_version.pk,
            ).update(
                verification_status="failed",
                verified_at=None,
            )
            failure = error

    if failure is not None:
        raise failure

    return stored_file

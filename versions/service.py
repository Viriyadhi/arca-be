from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast

from django.conf import settings
from django.core.exceptions import ValidationError

from files.models import File
from storage.compression import compress_file, decompress_file

from .delta import apply_delta, create_delta
from .models import FileVersion


def create_initial_version(stored_file: File) -> FileVersion:
    version = FileVersion(
        file=stored_file,
        version_number=1,
        size_bytes=stored_file.size_bytes,
        sha256=stored_file.sha256,
        created_at=stored_file.created_at,
    )
    version.full_clean()
    version.save()
    return version


def get_current_version(stored_file: File) -> FileVersion:
    current_version = (
        FileVersion.objects.filter(file_id=stored_file.pk)
        .order_by("-version_number")
        .first()
    )

    if current_version is None:
        raise ValidationError(
            "This file has no version history. Replacement cannot continue."
        )

    return current_version


def get_version_delta_paths(
    stored_file: File,
    version_number: int,
) -> tuple[str, Path]:
    if stored_file.pk is None or stored_file.owner_id is None:
        raise ValidationError("Save the file before creating version history.")

    if version_number < 1:
        raise ValidationError("The version number must be at least 1.")

    relative_path = (
        Path(f"user-{stored_file.owner_id}")
        / f"file-{stored_file.pk}"
        / f"v{version_number}.delta.zst"
    )

    storage_root = Path(settings.VERSION_STORAGE_PATH).resolve()
    full_path = (storage_root / relative_path).resolve()

    if not full_path.is_relative_to(storage_root):
        raise ValidationError("The version path must stay inside version storage.")

    return relative_path.as_posix(), full_path


def create_version_delta(
    newer_path: Path,
    older_path: Path,
    stored_delta_path: Path,
    *,
    working_directory: Path,
    compression_level: int = 3,
) -> tuple[int, int]:
    with TemporaryDirectory(dir=working_directory) as temporary_directory:
        delta_path = Path(temporary_directory) / "version.delta"

        create_delta(newer_path, older_path, delta_path)

        return compress_file(
            delta_path,
            stored_delta_path,
            level=compression_level,
        )


def rebuild_version(
    newer_path: Path,
    stored_delta_path: Path,
    rebuilt_path: Path,
    *,
    working_directory: Path,
    delta_size: int,
    expected_sha256: str,
) -> None:
    with TemporaryDirectory(dir=working_directory) as temporary_directory:
        delta_path = Path(temporary_directory) / "version.delta"

        decompress_file(
            stored_delta_path,
            delta_path,
            expected_size=delta_size,
        )

        apply_delta(
            newer_path,
            delta_path,
            rebuilt_path,
            expected_sha256=expected_sha256,
        )


def prepare_replacement_delta(
    stored_file: File,
    newer_path: Path,
    older_path: Path,
    *,
    working_directory: Path,
    compression_level: int = 3,
) -> tuple[FileVersion, str, int, int]:
    current_version = get_current_version(stored_file)
    relative_path, full_path = get_version_delta_paths(
        stored_file,
        cast(int, current_version.version_number),
    )

    storage_root = Path(settings.VERSION_STORAGE_PATH)
    if not storage_root.is_dir():
        raise ValidationError("Version storage directory is unavailable.")

    full_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)

    delta_size, compressed_size = create_version_delta(
        newer_path,
        older_path,
        full_path,
        working_directory=working_directory,
        compression_level=compression_level,
    )

    try:
        with TemporaryDirectory(dir=working_directory) as temporary_directory:
            rebuilt_path = Path(temporary_directory) / "previous-version"

            rebuild_version(
                newer_path,
                full_path,
                rebuilt_path,
                working_directory=working_directory,
                delta_size=delta_size,
                expected_sha256=cast(str, current_version.sha256),
            )
    except Exception:
        full_path.unlink(missing_ok=True)
        raise

    return current_version, relative_path, delta_size, compressed_size


def record_replacement_version(
    stored_file: File,
    current_version: FileVersion,
    *,
    size_bytes: int,
    file_sha256: str,
    relative_delta_path: str,
    delta_size: int,
    compressed_size: int,
) -> FileVersion:
    """Call inside the file replacement transaction, with its owner locked."""
    next_version = FileVersion(
        file=stored_file,
        version_number=cast(int, current_version.version_number) + 1,
        previous_version=current_version,
        size_bytes=size_bytes,
        sha256=file_sha256,
    )
    next_version.full_clean()

    # Django replaces these field declarations with instance value descriptors.
    current_version.delta_path = relative_delta_path  # pyright: ignore[reportAttributeAccessIssue]
    current_version.delta_size = delta_size  # pyright: ignore[reportAttributeAccessIssue]
    current_version.compressed_delta_size = compressed_size  # pyright: ignore[reportAttributeAccessIssue]
    current_version.compression_algorithm = "zstd"  # pyright: ignore[reportAttributeAccessIssue]
    current_version.full_clean()
    current_version.save(
        update_fields=[
            "delta_path",
            "delta_size",
            "compressed_delta_size",
            "compression_algorithm",
        ]
    )

    next_version.save()
    return next_version

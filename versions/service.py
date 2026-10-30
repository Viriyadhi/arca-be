from pathlib import Path
from tempfile import TemporaryDirectory

from storage.compression import compress_file, decompress_file

from .delta import apply_delta, create_delta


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

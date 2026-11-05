import hashlib
from dataclasses import dataclass
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory

from .capacity import ensure_available_space
from .compression import compress_file, decompress_file


@dataclass(frozen=True)
class RedundantCopyResult:
    original_size: int
    stored_size: int
    compression_algorithm: str | None
    sha256: str


def create_redundant_copy(
    source_path: Path,
    copy_path: Path,
    *,
    working_directory: Path,
    expected_sha256: str,
    compression_level: int = 3,
) -> RedundantCopyResult:
    copy_created = False

    try:
        with TemporaryDirectory(dir=working_directory) as temporary_directory:
            workspace = Path(temporary_directory)
            compressed_path = workspace / "candidate.zst"
            original_size, compressed_size = compress_file(
                source_path,
                compressed_path,
                level=compression_level,
            )

            compression_algorithm = None
            chosen_path = source_path

            if compressed_size < original_size:
                compression_algorithm = "zstd"
                chosen_path = compressed_path

            ensure_available_space(copy_path.parent, chosen_path.stat().st_size)
            with (
                chosen_path.open("rb") as chosen_file,
                copy_path.open("xb") as output_file,
            ):
                copy_created = True
                copyfileobj(chosen_file, output_file, length=1024 * 1024)

            verification_path = copy_path
            if compression_algorithm == "zstd":
                verification_path = workspace / "verified-original"
                decompress_file(
                    copy_path,
                    verification_path,
                    expected_size=original_size,
                )

            with verification_path.open("rb") as verification_file:
                actual_sha256 = hashlib.file_digest(
                    verification_file,
                    "sha256",
                ).hexdigest()

            if (
                actual_sha256 != expected_sha256
                or verification_path.stat().st_size != original_size
            ):
                raise ValueError("The redundant copy does not match the original file.")

            return RedundantCopyResult(
                original_size=original_size,
                stored_size=copy_path.stat().st_size,
                compression_algorithm=compression_algorithm,
                sha256=actual_sha256,
            )

    except Exception:
        if copy_created:
            copy_path.unlink(missing_ok=True)
        raise

import hashlib
import os
import subprocess
from pathlib import Path

from storage.capacity import ensure_available_space


def calculate_sha256(file_path: Path) -> str:
    with file_path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _run_xdelta(arguments: list[str], output_path: Path) -> None:
    environment = os.environ.copy()
    environment.pop("XDELTA", None)

    output_file = output_path.open("xb")

    try:
        with output_file:
            subprocess.run(
                ["xdelta3", "-c", *arguments],
                stdout=output_file,
                stderr=subprocess.PIPE,
                check=True,
                env=environment,
            )
    except (OSError, subprocess.CalledProcessError):
        output_path.unlink(missing_ok=True)
        raise


def create_delta(
    base_path: Path,
    target_path: Path,
    delta_path: Path,
) -> None:
    # The delta size is not known yet; the target size is an initial estimate.
    ensure_available_space(delta_path.parent, target_path.stat().st_size)
    _run_xdelta(
        [
            "-e",
            "-D",
            "-S",
            "none",
            "-s",
            str(base_path.resolve()),
            str(target_path.resolve()),
        ],
        delta_path,
    )


def apply_delta(
    base_path: Path,
    delta_path: Path,
    restored_path: Path,
    *,
    expected_sha256: str,
    expected_size: int | None = None,
) -> None:
    if expected_size is not None:
        ensure_available_space(restored_path.parent, expected_size)
    _run_xdelta(
        [
            "-d",
            "-D",
            "-R",
            "-s",
            str(base_path.resolve()),
            str(delta_path.resolve()),
        ],
        restored_path,
    )

    try:
        if expected_size is not None and restored_path.stat().st_size != expected_size:
            raise ValueError("The rebuilt file does not match the saved size.")
        if calculate_sha256(restored_path) != expected_sha256:
            raise ValueError("The rebuilt file does not match the saved version.")
    except (OSError, ValueError):
        restored_path.unlink(missing_ok=True)
        raise

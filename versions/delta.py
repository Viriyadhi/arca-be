import hashlib
import os
import subprocess
from pathlib import Path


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
) -> None:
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
        if calculate_sha256(restored_path) != expected_sha256:
            raise ValueError("The rebuilt file does not match the saved version.")
    except (OSError, ValueError):
        restored_path.unlink(missing_ok=True)
        raise

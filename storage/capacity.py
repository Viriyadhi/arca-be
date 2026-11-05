import errno
from pathlib import Path
from shutil import disk_usage
from typing import Protocol


class BinaryWriter(Protocol):
    def write(self, data: bytes, /) -> int: ...


def ensure_available_space(directory: Path, required_bytes: int) -> None:
    """Check the destination filesystem, including space already used by staging.

    This is a preflight check, not a reservation. A later write can still fail
    if another operation uses the remaining space first.
    """
    if required_bytes < 0:
        raise ValueError("The required storage size cannot be negative.")
    if not directory.is_dir():
        raise FileNotFoundError("The storage directory is unavailable.")
    if disk_usage(directory).free < required_bytes:
        raise OSError(
            errno.ENOSPC, "There is not enough free space to finish this operation."
        )


def is_storage_full(error: BaseException) -> bool:
    return isinstance(error, OSError) and error.errno in (errno.ENOSPC, errno.EDQUOT)


class SpaceCheckedWriter:
    """Check each output chunk so compressed output need not fit as raw input."""

    def __init__(self, output: BinaryWriter, directory: Path) -> None:
        self.output = output
        self.directory = directory

    def write(self, data: bytes) -> int:
        ensure_available_space(self.directory, len(data))
        return self.output.write(data)

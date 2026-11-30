"""Private replacement state on primary storage; callers hold the owner's DB lock."""

import os
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings

from versions.models import FileVersion
from versions.service import get_version_delta_paths

from .models import File


def _identity(path: Path) -> tuple[int, int] | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise OSError("Unexpected object in replacement storage.")
    return info.st_dev, info.st_ino


def _sync_directory(path: Path) -> None:
    if os.name != "nt":
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _private_directory(path: Path, *, create: bool) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        if not create:
            return False
        try:
            path.mkdir(mode=0o700)
            _sync_directory(path.parent)
        except FileExistsError:
            pass
        info = path.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise OSError("Unexpected replacement journal location.")
    return True


def _owner_directory(owner_id: int, *, create: bool = False) -> Path | None:
    private = Path(settings.PRIMARY_STORAGE_PATH) / ".replacements"
    owner = private / f"user-{owner_id}"
    if not _private_directory(private, create=create):
        return None
    return owner if _private_directory(owner, create=create) else None


@dataclass(frozen=True)
class Replacement:
    directory: Path
    predecessor: FileVersion
    delta_path: Path
    staged_delta: Path

    @property
    def incoming(self) -> Path:
        return self.directory / "incoming"

    @property
    def previous(self) -> Path:
        return self.directory / "previous"

    @classmethod
    def for_directory(cls, directory: Path, predecessor: FileVersion) -> "Replacement":
        _, token = directory.name.split("-", maxsplit=1)
        if not token or not token.isascii() or not token.replace("_", "a").isalnum():
            raise OSError("Invalid replacement journal name.")
        relative_path, delta_path = get_version_delta_paths(
            predecessor.file, predecessor.version_number
        )
        if delta_path != Path(settings.VERSION_STORAGE_PATH).resolve() / relative_path:
            raise OSError("Unexpected link in replacement delta storage.")
        staged_delta = delta_path.with_name(f".arca-{token}.delta")
        return cls(directory, predecessor, delta_path, staged_delta)

    @classmethod
    def start(
        cls, file: File, predecessor: FileVersion, temporary: Path
    ) -> "Replacement":
        owner_directory = _owner_directory(file.owner_id, create=True)
        assert owner_directory is not None
        parent = owner_directory / str(file.pk)
        token = temporary.name.removeprefix(".arca-upload-")
        record = cls.for_directory(parent / f"{predecessor.pk}-{token}", predecessor)
        if (
            _identity(record.delta_path) is not None
            or _identity(record.staged_delta) is not None
        ):
            raise FileExistsError("Version storage is already occupied.")
        _private_directory(parent, create=True)
        record.directory.mkdir(mode=0o700)
        _sync_directory(parent)
        return record

    def pin(self, temporary: Path, current: Path) -> None:
        os.link(current, self.previous)
        # Move the isolated upload into the private workspace. Both inodes remain
        # addressable until a fresh transaction determines which one committed.
        os.rename(temporary, self.incoming)
        with self.incoming.open("rb") as source:
            os.fsync(source.fileno())
        _sync_directory(self.directory)

    def publish_delta(self) -> None:
        with self.staged_delta.open("rb") as source:
            os.fsync(source.fileno())
        os.link(self.staged_delta, self.delta_path)
        _sync_directory(self.delta_path.parent)

    def publish_primary(self, current: Path) -> None:
        if _identity(current) != _identity(self.previous):
            raise OSError("The primary file changed during replacement.")
        publish = self.directory / "publish"
        os.link(self.incoming, publish)
        os.replace(publish, current)
        _sync_directory(current.parent)

    def _committed(self) -> bool:
        return FileVersion.objects.filter(
            previous_version_id=self.predecessor.pk, file_id=self.predecessor.file_id
        ).exists()

    def verify_read(self, current: Path) -> None:
        expected = _identity(self.incoming if self._committed() else self.previous)
        if expected is None or _identity(current) != expected:
            raise OSError("A file replacement needs reconciliation before download.")

    def settle(self, current: Path) -> None:
        old = _identity(self.previous)
        new = _identity(self.incoming)
        actual = _identity(current)
        committed = self._committed()

        if committed:
            if new is None or actual != new or _identity(self.delta_path) is None:
                raise OSError("Committed replacement storage needs review.")
        elif new is not None and actual == new:
            if old is None:
                raise OSError("The previous file is unavailable for rollback.")
            restore = self.directory / "rollback"
            if _identity(restore) is None:
                os.link(self.previous, restore)
            elif _identity(restore) != old:
                raise OSError("Unexpected replacement rollback file.")
            os.replace(restore, current)
            _sync_directory(current.parent)
        elif old is not None and actual != old:
            raise OSError("The primary file changed before replacement cleanup.")
        elif old is None and new is not None:
            raise OSError("The replacement's previous file is missing.")

        staged_delta = _identity(self.staged_delta)
        published_delta = _identity(self.delta_path)
        if not committed and published_delta is not None:
            if staged_delta is None or staged_delta != published_delta:
                raise OSError("The version delta changed before replacement cleanup.")
            self.delta_path.unlink()
            _sync_directory(self.delta_path.parent)
        if staged_delta is not None:
            if committed and staged_delta != published_delta:
                raise OSError("The committed delta changed before replacement cleanup.")
            self.staged_delta.unlink()
            _sync_directory(self.staged_delta.parent)

        # After this atomic rename the outcome is settled. Repeated cleanup can
        # remove the remaining private links even if an earlier worker stopped.
        finished = self.directory.with_name(f"finished-{self.directory.name}")
        os.rename(self.directory, finished)
        _sync_directory(finished.parent)
        shutil.rmtree(finished)
        finished.parent.rmdir()


def pending_file_ids(owner_id: int) -> set[int]:
    owner = _owner_directory(owner_id)
    if owner is None:
        return set()
    return {
        int(path.name)
        for path in owner.iterdir()
        if path.name.isascii() and path.name.isdecimal()
    }


def pending_directory(owner_id: int, file_id: int) -> Path | None:
    owner = _owner_directory(owner_id)
    if owner is None:
        return None
    parent = owner / str(file_id)
    return parent if _private_directory(parent, create=False) else None


def for_file(
    owner_id: int, file_id: int, *, cleanup: bool = False
) -> Replacement | None:
    parent = pending_directory(owner_id, file_id)
    if parent is None:
        return None
    record = None
    for path in parent.iterdir():
        _private_directory(path, create=False)
        if path.name.startswith("finished-"):
            if cleanup:
                shutil.rmtree(path)
            continue
        version_id, separator, _ = path.name.partition("-")
        if not separator or not version_id.isascii() or not version_id.isdecimal():
            raise OSError("Invalid replacement journal name.")
        if record is not None:
            raise OSError("Conflicting replacement records need review.")
        predecessor = FileVersion.objects.filter(
            file_id=file_id, pk=int(version_id)
        ).first()
        if predecessor is None:
            raise OSError("The replacement's previous version is unavailable.")
        record = Replacement.for_directory(path, predecessor)
    if cleanup and record is None:
        parent.rmdir()
    return record

# unittest initializes fixtures in setUp, rather than __init__.
# pyright: reportUninitializedInstanceVariable=false

import errno
import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch

import zstandard
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections
from django.test import SimpleTestCase, skipUnlessDBFeature

from files.services import get_file_path, replace_file
from versions.models import FileVersion

from .capacity import ensure_available_space
from .compression import compress_file, decompress_file
from .models import RedundantCopy
from .redundancy import create_redundant_copy
from .services import (
    get_file_protection,
    get_redundant_copy_paths,
    protect_file,
    recover_missing_file,
)
from .test_utils import StorageTestCase


class CompressionTests(SimpleTestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="arca-codec-tests-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_compressed_candidate_uses_output_size_for_capacity(self):
        original = self.root / "original"
        original.write_bytes(b"compressible\n" * 20000)
        compressed = self.root / "compressed"
        with patch(
            "storage.capacity.disk_usage", return_value=SimpleNamespace(free=4096)
        ):
            source_size, stored_size = compress_file(original, compressed)
        self.assertGreater(source_size, 4096)
        self.assertLess(stored_size, 4096)
        restored = self.root / "restored"
        decompress_file(compressed, restored, expected_size=source_size)
        self.assertEqual(restored.read_bytes(), original.read_bytes())

    def test_full_disk_removes_partial_compressed_output(self):
        original = self.root / "original"
        original.write_bytes(os.urandom(300000))
        compressed = self.root / "compressed"
        with (
            patch("storage.capacity.disk_usage", return_value=SimpleNamespace(free=0)),
            self.assertRaises(OSError) as caught,
        ):
            compress_file(original, compressed)
        self.assertEqual(caught.exception.errno, errno.ENOSPC)
        self.assertFalse(compressed.exists())

    def test_decompression_rejects_truncation_trailing_data_and_wrong_sizes(self):
        expected = b"verified bytes\n" * 1000
        compressed = zstandard.ZstdCompressor(write_checksum=True).compress(expected)
        for index, (data, size) in enumerate(
            (
                (compressed[:-1], len(expected)),
                (compressed + b"extra", len(expected)),
                (compressed, len(expected) - 1),
                (compressed, len(expected) + 1),
            )
        ):
            with self.subTest(index=index):
                source, target = (
                    self.root / f"source-{index}",
                    self.root / f"target-{index}",
                )
                source.write_bytes(data)
                with self.assertRaises((ValueError, zstandard.ZstdError)):
                    decompress_file(source, target, expected_size=size)
                self.assertFalse(target.exists())

    def test_capacity_failure_does_not_touch_existing_output(self):
        source, target = self.root / "compressed", self.root / "existing"
        source.write_bytes(zstandard.ZstdCompressor().compress(b"contents"))
        target.write_bytes(b"keep me")
        with (
            patch("storage.capacity.disk_usage", return_value=SimpleNamespace(free=0)),
            self.assertRaises(OSError),
        ):
            decompress_file(source, target, expected_size=8)
        self.assertEqual(target.read_bytes(), b"keep me")

    def test_equal_size_candidate_uses_raw_copy(self):
        original, backup = self.root / "original", self.root / "backup"
        original.write_bytes(b"original bytes")

        def equal_candidate(source, destination, **kwargs):
            size = source.stat().st_size
            destination.write_bytes(b"x" * size)
            return size, size

        with patch("storage.redundancy.compress_file", side_effect=equal_candidate):
            result = create_redundant_copy(
                original,
                backup,
                working_directory=self.root,
                expected_sha256=hashlib.sha256(original.read_bytes()).hexdigest(),
            )
        self.assertIsNone(result.compression_algorithm)
        self.assertEqual(backup.read_bytes(), original.read_bytes())

    def test_bad_source_checksum_removes_unverified_copy(self):
        original, backup = self.root / "original", self.root / "backup"
        original.write_bytes(b"compressible\n" * 1000)
        with self.assertRaises(ValueError):
            create_redundant_copy(
                original, backup, working_directory=self.root, expected_sha256="0" * 64
            )
        self.assertFalse(backup.exists())
        self.assertEqual(list(self.root.iterdir()), [original])

    def test_capacity_checks_missing_roots_and_negative_sizes(self):
        with self.assertRaises(FileNotFoundError):
            ensure_available_space(self.root / "missing", 1)
        with self.assertRaises(ValueError):
            ensure_available_space(self.root, -1)


class ProtectionTests(StorageTestCase):
    def test_compressed_raw_and_empty_copy_recover_original_bytes(self):
        for index, content in enumerate(
            (b"compressible\n" * 5000, os.urandom(50000), b"")
        ):
            with self.subTest(index=index):
                stored = self.upload(f"contents-{index}.bin", content)
                record = protect_file(self.owner, stored.pk)
                self.assertEqual(
                    record.compression_algorithm, "zstd" if index == 0 else None
                )
                before_history = FileVersion.objects.filter(file=stored).count()
                backup_path = get_redundant_copy_paths(stored)[1]
                backup_bytes = backup_path.read_bytes()
                primary = get_file_path(self.owner, stored)
                primary.unlink()
                recovered = recover_missing_file(self.owner, stored.pk)
                self.assertEqual(primary.read_bytes(), content)
                self.assertEqual(backup_path.read_bytes(), backup_bytes)
                self.assertFalse(recovered.has_been_restored)
                self.assertEqual(
                    FileVersion.objects.filter(file=stored).count(), before_history
                )

    def test_stale_pending_failed_and_missing_copies_are_unprotected(self):
        stored = self.upload()
        version = FileVersion.objects.get(file=stored)
        for state in ("pending", "failed"):
            RedundantCopy.objects.update_or_create(
                file=stored, defaults={"version": version, "verification_status": state}
            )
            self.assertFalse(
                get_file_protection(type(stored).objects.get(pk=stored.pk), version.pk)[
                    "is_protected"
                ]
            )
        protect_file(self.owner, stored.pk)
        replace_file(self.owner, stored.pk, SimpleUploadedFile("new", b"new current"))
        current = (
            FileVersion.objects.filter(file=stored).order_by("-version_number").first()
        )
        self.assertFalse(
            get_file_protection(type(stored).objects.get(pk=stored.pk), current.pk)[
                "is_protected"
            ]
        )
        protect_file(self.owner, stored.pk)
        get_redundant_copy_paths(stored)[1].unlink()
        self.assertFalse(
            get_file_protection(type(stored).objects.get(pk=stored.pk), current.pk)[
                "is_protected"
            ]
        )

    def test_failed_new_copy_keeps_previous_copy_and_primary_bytes(self):
        stored = self.upload()
        protect_file(self.owner, stored.pk)
        backup = get_redundant_copy_paths(stored)[1]
        before = backup.read_bytes()
        with (
            patch("storage.capacity.disk_usage", return_value=SimpleNamespace(free=0)),
            self.assertRaises(OSError),
        ):
            protect_file(self.owner, stored.pk)
        self.assertEqual(backup.read_bytes(), before)
        self.assertEqual(
            get_file_path(self.owner, stored).read_bytes(), b"example\n" * 1000
        )
        self.assertEqual(
            RedundantCopy.objects.get(file=stored).verification_status, "failed"
        )
        self.assertFalse(list(self.secondary.rglob(".arca-copy-*")))

    def test_recovery_capacity_failure_does_not_invalidate_good_backup(self):
        stored = self.upload()
        protect_file(self.owner, stored.pk)
        primary = get_file_path(self.owner, stored)
        primary.unlink()
        with (
            patch("storage.capacity.disk_usage", return_value=SimpleNamespace(free=0)),
            self.assertRaises(OSError),
        ):
            recover_missing_file(self.owner, stored.pk)
        self.assertFalse(primary.exists())
        self.assertEqual(
            RedundantCopy.objects.get(file=stored).verification_status, "verified"
        )

    def test_recovery_never_overwrites_existing_bytes(self):
        stored = self.upload()
        protect_file(self.owner, stored.pk)
        primary = get_file_path(self.owner, stored)
        primary.write_bytes(b"existing contents")
        with self.assertRaises(ValidationError):
            recover_missing_file(self.owner, stored.pk)
        self.assertEqual(primary.read_bytes(), b"existing contents")

    @skipUnlessDBFeature("has_select_for_update")
    def test_parallel_recoveries_preserve_one_verified_primary(self):
        stored = self.upload()
        protect_file(self.owner, stored.pk)
        get_file_path(self.owner, stored).unlink()
        owner_id, file_id = self.owner.pk, stored.pk
        start = Barrier(2)

        def recover_together():
            close_old_connections()
            try:
                owner = get_user_model().objects.get(pk=owner_id)
                start.wait(timeout=10)
                try:
                    recover_missing_file(owner, file_id)
                    return "recovered"
                except ValidationError:
                    return "already recovered"
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda _: recover_together(), range(2)))
        self.assertEqual(sorted(outcomes), ["already recovered", "recovered"])
        self.assertEqual(
            get_file_path(self.owner, stored).read_bytes(), b"example\n" * 1000
        )
        self.assertEqual(
            RedundantCopy.objects.get(file=stored).verification_status, "verified"
        )
        self.assertEqual(FileVersion.objects.filter(file=stored).count(), 1)

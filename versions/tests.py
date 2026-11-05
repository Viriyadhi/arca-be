import errno
import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, close_old_connections
from django.test import skipUnlessDBFeature

from files.services import get_file_path, replace_file
from storage.models import RedundantCopy
from storage.services import get_redundant_copy_paths, protect_file
from storage.test_utils import StorageTestCase

from .models import FileVersion
from .service import get_version_delta_paths, prepare_version_download


class VersionHistoryTests(StorageTestCase):
    def three_versions(self):
        contents = [
            b"version one\n" * 2000,
            b"version two\n" * 2200,
            b"version three\n" * 2400,
        ]
        stored = self.upload(
            name=f"history-{FileVersion.objects.count()}.txt", content=contents[0]
        )
        for content in contents[1:]:
            replace_file(self.owner, stored.pk, SimpleUploadedFile("new", content))
        return (
            stored,
            contents,
            list(FileVersion.objects.filter(file=stored).order_by("version_number")),
        )

    def test_multiple_reverse_deltas_reconstruct_every_version(self):
        stored, contents, versions = self.three_versions()
        for version, expected in zip(versions, contents, strict=True):
            with self.subTest(version=version.version_number):
                self.assertEqual(
                    self.read_download(
                        self.client.get(
                            f"/api/files/{stored.pk}/versions/{version.pk}/download/"
                        )
                    ),
                    expected,
                )
        self.assertEqual(versions[-1].delta_path, "")
        for version in versions[:-1]:
            self.assertTrue(
                get_version_delta_paths(stored, version.version_number)[1].is_file()
            )
        self.assertFalse(list(self.primary.rglob(".arca-history-*")))

    def test_history_does_not_recover_missing_latest(self):
        stored, _, versions = self.three_versions()
        protect_file(self.owner, stored.pk)
        primary_path = get_file_path(self.owner, stored)
        backup_path = get_redundant_copy_paths(stored)[1]
        backup_bytes = backup_path.read_bytes()
        backup_record = RedundantCopy.objects.filter(file=stored).values().get()
        history_records = list(
            FileVersion.objects.filter(file=stored).order_by("pk").values()
        )
        delta_bytes = {
            version.pk: get_version_delta_paths(stored, version.version_number)[
                1
            ].read_bytes()
            for version in versions[:-1]
        }
        primary_path.unlink()
        response = self.client.get(
            f"/api/files/{stored.pk}/versions/{versions[0].pk}/download/"
        )
        with self.subTest("request fails"):
            self.assertEqual(response.status_code, 503)
            self.assertFalse(response.streaming)
        with self.subTest("primary stays missing"):
            self.assertFalse(primary_path.exists())
        response.close()
        self.assertEqual(backup_path.read_bytes(), backup_bytes)
        self.assertEqual(
            RedundantCopy.objects.filter(file=stored).values().get(), backup_record
        )
        self.assertEqual(
            list(FileVersion.objects.filter(file=stored).order_by("pk").values()),
            history_records,
        )
        for version in versions[:-1]:
            self.assertEqual(
                get_version_delta_paths(stored, version.version_number)[1].read_bytes(),
                delta_bytes[version.pk],
            )
        self.assertFalse(list(self.primary.rglob(".arca-history-*")))

    def test_missing_and_corrupt_deltas_fail_without_partial_download(self):
        for missing in (False, True):
            with self.subTest(missing=missing):
                stored, contents, versions = self.three_versions()
                delta = get_version_delta_paths(stored, 1)[1]
                if missing:
                    delta.unlink()
                else:
                    delta.write_bytes(b"corrupt delta")
                response = self.client.get(
                    f"/api/files/{stored.pk}/versions/{versions[0].pk}/download/"
                )
                self.assertEqual(response.status_code, 503)
                self.assertFalse(response.streaming)
                self.assertEqual(
                    get_file_path(self.owner, stored).read_bytes(), contents[-1]
                )
                self.assertFalse(list(self.primary.rglob(".arca-history-*")))

    def test_history_source_is_stable_across_concurrent_replacement(self):
        stored, contents, versions = self.three_versions()

        def replaced_after_capture(*args, **kwargs):
            replace_file(
                self.owner, stored.pk, SimpleUploadedFile("new", b"fourth version")
            )
            return prepare_version_download(*args, **kwargs)

        with patch(
            "versions.views.prepare_version_download",
            side_effect=replaced_after_capture,
        ):
            response = self.client.get(
                f"/api/files/{stored.pk}/versions/{versions[0].pk}/download/"
            )
            self.assertEqual(self.read_download(response), contents[0])
        self.assertEqual(FileVersion.objects.filter(file=stored).count(), 4)

    def test_failed_delta_generation_preserves_current_file_and_version_metadata(self):
        stored = self.upload()
        current = FileVersion.objects.get(file=stored)
        with (
            patch(
                "versions.delta.subprocess.run",
                side_effect=subprocess.CalledProcessError(1, "xdelta3"),
            ),
            self.assertRaises(subprocess.CalledProcessError),
        ):
            replace_file(
                self.owner, stored.pk, SimpleUploadedFile("new", b"replacement")
            )
        current.refresh_from_db()
        self.assertEqual(FileVersion.objects.filter(file=stored).count(), 1)
        self.assertEqual(current.delta_path, "")
        self.assertEqual(
            get_file_path(self.owner, stored).read_bytes(), b"example\n" * 1000
        )
        self.assertFalse(list(self.history.rglob("*.delta.zst")))
        self.assertFalse(list(self.primary.rglob(".arca-replace-*")))
        self.assertFalse(list(self.primary.rglob(".arca-upload-*")))

    def test_database_failure_after_delta_generation_removes_unreferenced_delta(self):
        stored = self.upload()
        with (
            patch(
                "files.services.record_replacement_version",
                side_effect=DatabaseError("save failed"),
            ),
            self.assertRaises(DatabaseError),
        ):
            replace_file(
                self.owner, stored.pk, SimpleUploadedFile("new", b"replacement")
            )
        self.assertEqual(FileVersion.objects.filter(file=stored).count(), 1)
        self.assertFalse(list(self.history.rglob("*.delta.zst")))
        self.assertEqual(
            get_file_path(self.owner, stored).read_bytes(), b"example\n" * 1000
        )

    def test_insufficient_history_workspace_returns_507(self):
        stored, _, versions = self.three_versions()
        with patch("storage.capacity.disk_usage", return_value=SimpleNamespace(free=0)):
            response = self.client.get(
                f"/api/files/{stored.pk}/versions/{versions[0].pk}/download/"
            )
        self.assertEqual(response.status_code, 507)
        self.assertFalse(list(self.primary.rglob(".arca-history-*")))

    def test_replacement_capacity_failure_preserves_existing_content(self):
        stored = self.upload()
        with (
            patch("storage.capacity.disk_usage", return_value=SimpleNamespace(free=0)),
            self.assertRaises(OSError) as caught,
        ):
            replace_file(
                self.owner, stored.pk, SimpleUploadedFile("new", b"replacement")
            )
        self.assertEqual(caught.exception.errno, errno.ENOSPC)
        self.assertEqual(FileVersion.objects.filter(file=stored).count(), 1)
        self.assertEqual(
            get_file_path(self.owner, stored).read_bytes(), b"example\n" * 1000
        )

    @skipUnlessDBFeature("has_select_for_update")
    def test_parallel_replacements_preserve_a_linear_reconstructable_history(self):
        stored = self.upload()
        owner_id, file_id = self.owner.pk, stored.pk
        start = Barrier(2)
        replacements = (b"parallel first\n" * 2000, b"parallel second\n" * 2200)

        def replace_together(content):
            close_old_connections()
            try:
                owner = get_user_model().objects.get(pk=owner_id)
                start.wait(timeout=10)
                replace_file(owner, file_id, SimpleUploadedFile("new", content))
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(replace_together, replacements))
        versions = list(
            FileVersion.objects.filter(file=stored).order_by("version_number")
        )
        self.assertEqual([item.version_number for item in versions], [1, 2, 3])
        downloaded = [
            self.read_download(
                self.client.get(f"/api/files/{file_id}/versions/{item.pk}/download/")
            )
            for item in versions
        ]
        self.assertEqual(downloaded[0], b"example\n" * 1000)
        self.assertEqual(set(downloaded[1:]), set(replacements))

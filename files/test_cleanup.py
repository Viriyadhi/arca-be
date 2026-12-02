import os
from unittest import skipUnless
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import OperationalError, connection
from django.test import skipUnlessDBFeature
from django.test.client import BOUNDARY, MULTIPART_CONTENT, encode_multipart

from storage.test_utils import StorageTestCase
from versions.models import FileVersion

from . import services


class FolderGroupCleanupTests(StorageTestCase):
    def fail_next_commit(self):
        commit = connection._commit
        failed = False

        def fail_once():
            nonlocal failed
            if not failed:
                failed = True
                raise OperationalError("Commit failed.")
            return commit()

        return fail_once

    def test_failed_replacement_cleanup_restores_bytes_in_a_later_deletion_group(self):
        folder = services.create_folder(self.owner, "Tree")
        child = services.create_folder(self.owner, "Child", folder)
        stored = self.upload("notes.txt", b"old bytes", folder=child)
        cleanup = services._cleanup_file_replacement

        def delete_then_cleanup(*args, **kwargs):
            services.delete_folder(self.owner, folder.pk)
            return cleanup(*args, **kwargs)

        with (
            patch.object(connection, "_commit", side_effect=self.fail_next_commit()),
            patch.object(
                services, "_cleanup_file_replacement", side_effect=delete_then_cleanup
            ),
            self.assertRaises(OperationalError),
        ):
            services.replace_file(
                self.owner, stored.pk, SimpleUploadedFile("new", b"new bytes")
            )

        stored.refresh_from_db()
        self.assertIsNotNone(stored.deleted_at)
        self.assertEqual(stored.deleted_with_id, folder.pk)
        self.assertFalse(stored.has_been_restored)
        self.assertEqual(FileVersion.objects.filter(file=stored).count(), 1)
        self.assertFalse(list(self.history.rglob("*.delta.zst")))
        self.assertFalse(list(self.primary.rglob(".arca-replace-*")))
        services.restore_folder(self.owner, folder.pk)
        stored.refresh_from_db()
        self.assertEqual(
            services.get_file_path(self.owner, stored).read_bytes(), b"old bytes"
        )
        self.assertTrue(stored.has_been_restored)

    def test_failed_deletion_cleanup_removes_alias_after_later_group_deletion(self):
        folder = services.create_folder(self.owner, "Tree")
        child = services.create_folder(self.owner, "Child", folder)
        stored = self.upload("notes.txt", b"old bytes", folder=child)
        retained_file = services.get_deleted_file_path(self.owner, stored)
        cleanup = services._cleanup_file_deletion

        def delete_group_then_cleanup(*args, **kwargs):
            services.delete_folder(self.owner, folder.pk)
            return cleanup(*args, **kwargs)

        with (
            patch.object(connection, "_commit", side_effect=self.fail_next_commit()),
            patch.object(
                services, "_cleanup_file_deletion", side_effect=delete_group_then_cleanup
            ),
            self.assertRaises(OperationalError),
        ):
            services.delete_file(self.owner, stored.pk)

        self.assertFalse(retained_file.exists())
        services.restore_folder(self.owner, folder.pk)
        services.delete_file(self.owner, stored.pk)
        stored.refresh_from_db()
        self.assertIsNotNone(stored.deleted_at)
        self.assertTrue(stored.has_been_restored)
        self.assertIsNone(stored.deleted_with_id)
        self.assertEqual(retained_file.read_bytes(), b"old bytes")


@skipUnless(hasattr(os, "fork"), "Requires process isolation with fork.")
class ReplacementInterruptionTests(StorageTestCase):
    def stop_replacement_at_commit(self, file_id, content, *, commit_first):
        connection.close()
        pid = os.fork()
        if pid == 0:
            commit = connection._commit

            def stop_at_commit():
                if commit_first:
                    commit()
                os._exit(71)

            try:
                with patch.object(connection, "_commit", side_effect=stop_at_commit):
                    services.replace_file(
                        self.owner, file_id, SimpleUploadedFile("new.txt", content)
                    )
            finally:
                os._exit(72)

        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 71)

    @skipUnlessDBFeature("has_select_for_update")
    def test_uncommitted_replacement_never_downloads_and_retry_preserves_history(self):
        original = b"first content"
        interrupted = b"other content"
        self.assertEqual(len(original), len(interrupted))
        stored = self.upload(content=original)
        first_version = FileVersion.objects.get(file=stored)
        self.stop_replacement_at_commit(stored.pk, interrupted, commit_first=False)

        primary = services.get_file_path(self.owner, stored)
        self.assertEqual(FileVersion.objects.filter(file=stored).count(), 1)
        for response in (
            self.client.get(f"/api/files/{stored.pk}/download/"),
            self.client.post(
                "/api/files/download/",
                {"file_ids": [stored.pk]},
                content_type="application/json",
            ),
            self.client.get(
                f"/api/files/{stored.pk}/versions/{first_version.pk}/download/"
            ),
        ):
            try:
                self.assertEqual(response.status_code, 503)
                self.assertFalse(response.streaming)
            finally:
                response.close()

        self.assertEqual(primary.read_bytes(), interrupted)
        final = b"successful retry"
        stage_upload = services._stage_uploaded_file

        def stage_after_rollback(*args):
            self.assertEqual(primary.read_bytes(), original)
            return stage_upload(*args)

        with patch.object(
            services, "_stage_uploaded_file", side_effect=stage_after_rollback
        ):
            response = self.client.put(
                f"/api/files/{stored.pk}/content/",
                encode_multipart(
                    BOUNDARY, {"file": SimpleUploadedFile("retry.txt", final)}
                ),
                content_type=MULTIPART_CONTENT,
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"file", "warning"})
        self.assertEqual(response.json()["file"]["id"], stored.pk)
        self.assertIsNone(response.json()["warning"])
        self.assertEqual(
            self.read_download(self.client.get(f"/api/files/{stored.pk}/download/")),
            final,
        )
        self.assertEqual(
            self.read_download(
                self.client.get(
                    f"/api/files/{stored.pk}/versions/{first_version.pk}/download/"
                )
            ),
            original,
        )
        self.assertEqual(
            list(
                FileVersion.objects.filter(file=stored)
                .order_by("version_number")
                .values_list("size_bytes", flat=True)
            ),
            [len(original), len(final)],
        )

    @skipUnlessDBFeature("has_select_for_update")
    def test_committed_replacement_stays_downloadable_and_retry_keeps_both_versions(self):
        original = b"first content"
        committed = b"other content"
        stored = self.upload(content=original)
        self.stop_replacement_at_commit(stored.pk, committed, commit_first=True)

        first, second = FileVersion.objects.filter(file=stored).order_by("version_number")
        self.assertEqual(
            self.read_download(self.client.get(f"/api/files/{stored.pk}/download/")),
            committed,
        )
        services.replace_file(
            self.owner, stored.pk, SimpleUploadedFile("retry.txt", b"third content")
        )
        for version, content in ((first, original), (second, committed)):
            with self.subTest(version=version.version_number):
                self.assertEqual(
                    self.read_download(
                        self.client.get(
                            f"/api/files/{stored.pk}/versions/{version.pk}/download/"
                        )
                    ),
                    content,
                )

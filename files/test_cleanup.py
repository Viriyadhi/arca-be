from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import OperationalError, connection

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

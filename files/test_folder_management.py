import errno
import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from threading import Barrier
from unittest.mock import patch
from zipfile import ZipFile

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, OperationalError, close_old_connections, connection
from django.test import Client, SimpleTestCase, skipUnlessDBFeature

from quotas.models import Quota
from quotas.services import get_user_quota_usage
from storage.models import RedundantCopy
from storage.services import get_redundant_copy_paths, protect_file
from storage.test_utils import StorageTestCase
from versions.models import FileVersion

from .models import File, Folder
from .services import (
    create_folder,
    delete_file,
    get_deleted_file_path,
    get_file_path,
    get_folder_path,
    replace_file,
    restore_file,
)


class FolderManagementTests(StorageTestCase):
    def change(self, folder, body):
        return self.client.patch(
            f"/api/folders/{folder.pk}/", body, content_type="application/json"
        )

    def test_rename_and_move_tree_keep_ids_retained_files_history_and_copies(self):
        tree = create_folder(self.owner, "Tree")
        child = create_folder(self.owner, "Child", tree)
        destination = create_folder(self.owner, "Destination")
        stored = self.upload("notes.txt", b"first version", folder=child)
        replace_file(self.owner, stored.pk, SimpleUploadedFile("notes.txt", b"latest"))
        protect_file(self.owner, stored.pk)
        retained = self.upload("deleted.txt", b"retained", folder=child)
        delete_file(self.owner, retained.pk)
        retained_path = get_deleted_file_path(self.owner, retained)
        versions = list(FileVersion.objects.values().order_by("pk"))
        copies = list(RedundantCopy.objects.values().order_by("pk"))
        quota = list(Quota.objects.values().order_by("pk"))
        usage = get_user_quota_usage(self.owner)
        original_copy_path = get_redundant_copy_paths(stored)[1]
        ids = list(Folder.objects.values_list("pk", flat=True).order_by("pk"))

        for body, expected in (
            ({"name": "Renamed"}, "/Renamed"),
            ({"parent_id": destination.pk}, "/Destination/Renamed"),
            ({"parent_id": None}, "/Renamed"),
        ):
            response = self.change(tree, body)
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json()["folder"]["path"], expected)
            self.assertEqual(
                response.json(), self.client.get(f"/api/folders/{tree.pk}/").json()
            )
            child.refresh_from_db()
            stored.refresh_from_db()
            retained.refresh_from_db()
            self.assertEqual(child.parent_id, tree.pk)
            self.assertEqual(stored.folder_id, child.pk)
            self.assertEqual(retained.folder_id, child.pk)
            self.assertEqual(get_file_path(self.owner, stored).read_bytes(), b"latest")
            self.assertEqual(retained_path.read_bytes(), b"retained")
            self.assertEqual(get_redundant_copy_paths(stored)[1], original_copy_path)
            self.assertEqual(
                list(FileVersion.objects.values().order_by("pk")), versions
            )
            self.assertEqual(
                list(RedundantCopy.objects.values().order_by("pk")), copies
            )
            self.assertEqual(list(Quota.objects.values().order_by("pk")), quota)
            self.assertEqual(get_user_quota_usage(self.owner), usage)
            self.assertEqual(
                list(Folder.objects.values_list("pk", flat=True).order_by("pk")), ids
            )
        restore_file(self.owner, retained.pk)
        retained.refresh_from_db()
        self.assertEqual(get_file_path(self.owner, retained).read_bytes(), b"retained")
        self.assertFalse((get_folder_path(self.owner) / "Tree").exists())

    def test_validation_ownership_cycles_and_case_sensitive_conflicts(self):
        tree = create_folder(self.owner, "Tree")
        child = create_folder(self.owner, "Child", tree)
        private = create_folder(self.other, "Private")
        create_folder(self.owner, "Taken")
        self.upload("occupied.txt", b"file")
        for body in (
            {},
            [],
            {"name": "X", "parent_id": None},
            {"name": "X", "extra": 1},
            {"folder_id": None},
            {"name": None},
            {"name": True},
            {"name": ""},
            {"name": ".."},
            {"name": "a/b"},
            {"name": "a\\b"},
            {"name": "Taken"},
            {"name": "occupied.txt"},
            {"parent_id": tree.pk},
            {"parent_id": child.pk},
            {"parent_id": True},
            {"parent_id": 0},
            {"parent_id": -1},
            {"parent_id": "1"},
            {"parent_id": 1.5},
        ):
            with self.subTest(body=body):
                self.assertEqual(self.change(tree, body).status_code, 400)
                tree.refresh_from_db()
                self.assertEqual(tree.name, "Tree")
                self.assertIsNone(tree.parent_id)
                self.assertTrue(get_folder_path(self.owner, tree).is_dir())
        self.assertEqual(self.change(tree, {"parent_id": private.pk}).status_code, 404)
        self.assertEqual(self.change(private, {"name": "Secret"}).status_code, 404)
        self.assertEqual(self.change(tree, {"parent_id": 999999}).status_code, 404)
        self.assertEqual(self.change(tree, {"name": "taken"}).status_code, 200)
        self.assertEqual(self.change(tree, {"name": "taken"}).status_code, 200)
        self.assertEqual(self.change(tree, {"parent_id": None}).status_code, 200)

    def test_move_rejects_file_folder_and_untracked_destination_collisions(self):
        tree = create_folder(self.owner, "Tree")
        destination = create_folder(self.owner, "Destination")
        conflict = create_folder(self.owner, "Tree", destination)
        self.assertEqual(
            self.change(tree, {"parent_id": destination.pk}).status_code, 400
        )
        get_folder_path(self.owner, conflict).rmdir()
        conflict.delete()
        stored = self.upload("Tree", b"file", folder=destination)
        self.assertEqual(
            self.change(tree, {"parent_id": destination.pk}).status_code, 400
        )
        delete_file(self.owner, stored.pk)
        untracked = get_folder_path(self.owner, destination) / "Tree"
        untracked.mkdir()
        (untracked / "keep.txt").write_bytes(b"untouched")
        self.assertEqual(
            self.change(tree, {"parent_id": destination.pk}).status_code, 400
        )
        self.assertEqual((untracked / "keep.txt").read_bytes(), b"untouched")
        self.assertTrue(get_folder_path(self.owner, tree).is_dir())

    def test_missing_or_symlink_source_destination_never_moves_bytes(self):
        tree = create_folder(self.owner, "Tree")
        destination = create_folder(self.owner, "Destination")
        destination_path = get_folder_path(self.owner, destination)
        destination_path.rmdir()
        self.assertEqual(
            self.change(tree, {"parent_id": destination.pk}).status_code, 404
        )
        destination_path.symlink_to(self.incoming, target_is_directory=True)
        self.assertEqual(
            self.change(tree, {"parent_id": destination.pk}).status_code, 400
        )
        self.assertFalse((self.incoming / "Tree").exists())
        source = get_folder_path(self.owner, tree)
        source.rmdir()
        self.assertEqual(self.change(tree, {"name": "Renamed"}).status_code, 404)
        source.symlink_to(self.incoming, target_is_directory=True)
        self.assertEqual(self.change(tree, {"name": "Renamed"}).status_code, 400)
        tree.refresh_from_db()
        self.assertEqual(tree.name, "Tree")

    def test_database_failure_after_directory_move_restores_original_tree(self):
        tree = create_folder(self.owner, "Tree")
        stored = self.upload("notes.txt", b"keep", folder=tree)
        with patch.object(Folder, "save", side_effect=DatabaseError("unavailable")):
            response = self.change(tree, {"name": "Renamed"})
        self.assertEqual(response.status_code, 503)
        tree.refresh_from_db()
        self.assertEqual(tree.name, "Tree")
        self.assertEqual(get_file_path(self.owner, stored).read_bytes(), b"keep")
        self.assertFalse((get_folder_path(self.owner) / "Renamed").exists())

    def test_directory_io_failure_keeps_tree_and_returns_storage_error(self):
        tree = create_folder(self.owner, "Tree")
        stored = self.upload("keep.txt", b"keep", folder=tree)
        for error, status in (
            (OSError(errno.EIO, "I/O unavailable"), 503),
            (OSError(errno.ENOSPC, "No space"), 507),
        ):
            with self.subTest(error=error.errno):
                with patch("files.services._rename_directory", side_effect=error):
                    response = self.change(tree, {"name": "Renamed"})
                self.assertEqual(response.status_code, status)
                tree.refresh_from_db()
                self.assertEqual(tree.name, "Tree")
                self.assertEqual(
                    get_file_path(self.owner, stored).read_bytes(), b"keep"
                )
                self.assertFalse((get_folder_path(self.owner) / "Renamed").exists())

    def test_folder_mutation_requires_session_and_csrf(self):
        tree = create_folder(self.owner, "Tree")
        anonymous = Client(enforce_csrf_checks=True)
        token = self.client.cookies["csrftoken"].value
        anonymous.cookies["csrftoken"] = token
        self.assertEqual(
            anonymous.patch(
                f"/api/folders/{tree.pk}/",
                {"name": "X"},
                content_type="application/json",
                HTTP_X_CSRFTOKEN=token,
            ).status_code,
            401,
        )
        no_token = Client(enforce_csrf_checks=True)
        no_token.force_login(self.owner)
        self.assertEqual(
            no_token.patch(
                f"/api/folders/{tree.pk}/",
                {"name": "X"},
                content_type="application/json",
            ).status_code,
            403,
        )


class FolderZipTests(StorageTestCase):
    def download(self, body):
        return self.client.post(
            "/api/files/download/", body, content_type="application/json"
        )

    def test_recursive_mixed_selection_keeps_empty_dirs_and_deduplicates_overlap(self):
        documents = create_folder(self.owner, "Documents")
        child = create_folder(self.owner, "Child", documents)
        create_folder(self.owner, "Empty", child)
        stored = self.upload("nested.txt", b"nested", folder=child)
        root_file = self.upload("root.txt", b"root")
        deleted = self.upload("deleted.txt", b"deleted", folder=child)
        delete_file(self.owner, deleted.pk)
        (get_folder_path(self.owner, child) / "untracked.txt").write_bytes(b"untracked")
        self.upload("secret.txt", b"secret", owner=self.other)
        response = self.download(
            {
                "folder_ids": [documents.pk, child.pk, documents.pk],
                "file_ids": [stored.pk, stored.pk, root_file.pk],
            }
        )
        with ZipFile(io.BytesIO(self.read_download(response))) as archive:
            names = archive.namelist()
            self.assertEqual(len(names), len(set(names)))
            self.assertEqual(
                set(names),
                {
                    "Documents/",
                    "Documents/Child/",
                    "Documents/Child/Empty/",
                    "Documents/Child/nested.txt",
                    "root.txt",
                },
            )
            self.assertEqual(archive.read("Documents/Child/nested.txt"), b"nested")
            self.assertEqual(archive.read("root.txt"), b"root")
        for body in (
            {"folder_ids": [child.pk]},
            {"folder_ids": [child.pk], "file_ids": []},
        ):
            with ZipFile(
                io.BytesIO(self.read_download(self.download(body)))
            ) as archive:
                self.assertIn("Documents/Child/Empty/", archive.namelist())

    def test_empty_folder_zip_and_file_only_backward_compatibility(self):
        empty = create_folder(self.owner, "Empty")
        with ZipFile(
            io.BytesIO(self.read_download(self.download({"folder_ids": [empty.pk]})))
        ) as archive:
            self.assertEqual(archive.namelist(), ["Empty/"])
        stored = self.upload("root.txt", b"root")
        with ZipFile(
            io.BytesIO(
                self.read_download(
                    self.download({"file_ids": [stored.pk], "folder_ids": []})
                )
            )
        ) as archive:
            self.assertEqual(archive.namelist(), ["root.txt"])

    def test_invalid_selection_and_foreign_or_deleted_ids_fail_whole_download(self):
        folder = create_folder(self.owner, "Owned")
        private = create_folder(self.other, "Private")
        owned = self.upload("owned.txt", folder=folder)
        foreign = self.upload("foreign.txt", owner=self.other)
        deleted = self.upload("deleted.txt", folder=folder)
        delete_file(self.owner, deleted.pk)
        for body in (
            {},
            [],
            {"folder_ids": []},
            {"file_ids": [], "folder_ids": []},
            {"folder_ids": True},
            {"folder_ids": [True]},
            {"folder_ids": [0]},
            {"folder_ids": [-1]},
            {"folder_ids": ["1"]},
            {"file_ids": [True]},
            {"file_ids": "1"},
            {"folder_ids": None},
        ):
            with self.subTest(body=body):
                self.assertEqual(self.download(body).status_code, 400)
        for body in (
            {"folder_ids": [folder.pk, private.pk]},
            {"folder_ids": [999999]},
            {"file_ids": [owned.pk, foreign.pk]},
            {"file_ids": [deleted.pk]},
        ):
            with self.subTest(body=body):
                self.assertEqual(self.download(body).status_code, 404)

    def test_missing_descendant_fails_without_recovery_or_state_changes(self):
        folder = create_folder(self.owner, "Tree")
        stored = self.upload("notes.txt", b"keep", folder=folder)
        protect_file(self.owner, stored.pk)
        before_files = list(File.objects.values())
        before_copies = list(RedundantCopy.objects.values())
        get_file_path(self.owner, stored).unlink()
        response = self.download({"folder_ids": [folder.pk]})
        self.assertEqual(response.status_code, 503)
        self.assertFalse(get_file_path(self.owner, stored).exists())
        self.assertEqual(list(File.objects.values()), before_files)
        self.assertEqual(list(RedundantCopy.objects.values()), before_copies)
        self.assertEqual(
            list(get_folder_path(self.owner).iterdir()),
            [get_folder_path(self.owner, folder)],
        )

    def test_zip_io_failure_closes_workspace_and_preserves_metadata(self):
        folder = create_folder(self.owner, "Tree")
        stored = self.upload("notes.txt", b"keep", folder=folder)
        opened = []

        def temporary(*args, **kwargs):
            workspace = TemporaryFile(*args, **kwargs)  # noqa: SIM115 - Service owns and closes it; asserted below.
            opened.append(workspace)
            return workspace

        files_before = list(File.objects.values())
        for error, status in (
            (OSError(errno.EIO, "I/O unavailable"), 503),
            (OSError(errno.ENOSPC, "No space"), 507),
        ):
            with self.subTest(error=error.errno):
                with (
                    patch("files.downloads.TemporaryFile", side_effect=temporary),
                    patch("files.downloads.copyfileobj", side_effect=error),
                ):
                    response = self.download({"folder_ids": [folder.pk]})
                self.assertEqual(response.status_code, status)
                self.assertTrue(opened)
                self.assertTrue(all(workspace.closed for workspace in opened))
                self.assertEqual(list(File.objects.values()), files_before)
                self.assertEqual(
                    get_file_path(self.owner, stored).read_bytes(), b"keep"
                )


class FolderRecoveryTests(StorageTestCase):
    def delete_folder(self, folder):
        return self.client.delete(f"/api/folders/{folder.pk}/")

    def restore_folder(self, folder):
        return self.client.post(f"/api/folders/{folder.pk}/restore/")

    def test_group_restore_preserves_prior_deletions_history_copies_and_quota(self):
        tree = create_folder(self.owner, "Tree")
        child = create_folder(self.owner, "Child", tree)
        empty = create_folder(self.owner, "Empty", child)
        stored = self.upload("active.txt", b"old", folder=child)
        replace_file(self.owner, stored.pk, SimpleUploadedFile("active.txt", b"new"))
        protect_file(self.owner, stored.pk)
        deleted = self.upload("already-deleted.txt", b"retained", folder=child)
        delete_file(self.owner, deleted.pk)
        deleted.refresh_from_db()
        old_deleted_at = deleted.deleted_at
        versions = list(FileVersion.objects.values().order_by("pk"))
        copies = list(RedundantCopy.objects.values().order_by("pk"))
        quota = list(Quota.objects.values().order_by("pk"))
        usage = get_user_quota_usage(self.owner)
        ids = list(Folder.objects.values_list("pk", flat=True).order_by("pk"))
        self.assertEqual(self.delete_folder(tree).status_code, 204)
        self.assertEqual(self.client.get("/api/folders/").json()["folders"], [])
        self.assertEqual(
            self.client.get("/api/files/", {"search": "active"}).json()["files"], []
        )
        for folder in (tree, child, empty):
            self.assertEqual(
                self.client.get(f"/api/folders/{folder.pk}/").status_code, 404
            )
        self.assertEqual(self.client.get(f"/api/files/{stored.pk}/").status_code, 404)
        self.assertEqual(
            self.client.post(f"/api/files/{stored.pk}/restore/").status_code, 400
        )
        self.assertEqual(self.restore_folder(tree).status_code, 200)
        stored.refresh_from_db()
        deleted.refresh_from_db()
        self.assertIsNone(stored.deleted_at)
        self.assertTrue(stored.has_been_restored)
        self.assertEqual(deleted.deleted_at, old_deleted_at)
        self.assertFalse(deleted.has_been_restored)
        self.assertEqual(get_file_path(self.owner, stored).read_bytes(), b"new")
        self.assertTrue(get_folder_path(self.owner, empty).is_dir())
        self.assertEqual(list(FileVersion.objects.values().order_by("pk")), versions)
        self.assertEqual(list(RedundantCopy.objects.values().order_by("pk")), copies)
        self.assertEqual(list(Quota.objects.values().order_by("pk")), quota)
        self.assertEqual(get_user_quota_usage(self.owner), usage)
        self.assertEqual(
            list(Folder.objects.values_list("pk", flat=True).order_by("pk")), ids
        )

    def test_predeleted_child_group_remains_deleted_after_parent_group_restore(self):
        tree = create_folder(self.owner, "Tree")
        hidden = create_folder(self.owner, "Hidden", tree)
        stored = self.upload("hidden.txt", b"hidden", folder=hidden)
        sibling = self.upload("active.txt", b"active", folder=tree)
        self.assertEqual(self.delete_folder(hidden).status_code, 204)
        hidden.refresh_from_db()
        previous = hidden.deleted_at
        self.assertEqual(self.delete_folder(tree).status_code, 204)
        self.assertEqual(self.restore_folder(hidden).status_code, 400)
        self.assertEqual(self.restore_folder(tree).status_code, 200)
        hidden.refresh_from_db()
        stored.refresh_from_db()
        sibling.refresh_from_db()
        self.assertEqual(hidden.deleted_at, previous)
        self.assertIsNotNone(stored.deleted_at)
        self.assertFalse(stored.has_been_restored)
        self.assertIsNone(sibling.deleted_at)
        self.assertEqual(self.restore_folder(hidden).status_code, 200)
        stored.refresh_from_db()
        self.assertTrue(stored.has_been_restored)
        self.assertEqual(get_file_path(self.owner, stored).read_bytes(), b"hidden")

    def test_restore_conflict_is_atomic_and_can_be_retried_without_consuming_allowance(
        self,
    ):
        tree = create_folder(self.owner, "Tree")
        child = create_folder(self.owner, "Child", tree)
        stored = self.upload("notes.txt", b"keep", folder=child)
        self.assertEqual(self.delete_folder(tree).status_code, 204)
        conflict = create_folder(self.owner, "Tree")
        self.assertEqual(self.restore_folder(tree).status_code, 400)
        stored.refresh_from_db()
        self.assertIsNotNone(stored.deleted_at)
        self.assertFalse(stored.has_been_restored)
        self.assertEqual(
            self.client.patch(
                f"/api/folders/{conflict.pk}/",
                {"name": "Elsewhere"},
                content_type="application/json",
            ).status_code,
            200,
        )
        self.assertEqual(self.restore_folder(tree).status_code, 200)
        self.assertEqual(get_file_path(self.owner, stored).read_bytes(), b"keep")

    def test_restore_requires_group_root_and_owner(
        self,
    ):
        tree = create_folder(self.owner, "Tree")
        child = create_folder(self.owner, "Child", tree)
        stored = self.upload("notes.txt", b"keep", folder=child)
        private = create_folder(self.other, "Private")
        self.assertEqual(self.delete_folder(private).status_code, 404)
        self.assertEqual(self.restore_folder(private).status_code, 404)
        self.assertEqual(self.delete_folder(tree).status_code, 204)
        self.assertEqual(self.restore_folder(child).status_code, 400)
        self.assertEqual(self.restore_folder(tree).status_code, 200)
        self.assertEqual(self.restore_folder(tree).status_code, 404)
        stored.refresh_from_db()
        self.assertIsNone(stored.deleted_at)
        self.assertEqual(get_file_path(self.owner, stored).read_bytes(), b"keep")

    def test_restored_folder_can_be_deleted_again_but_group_cannot_be_restored(self):
        tree = create_folder(self.owner, "Tree")
        child = create_folder(self.owner, "Child", tree)
        restored = self.upload("restored.txt", b"original", folder=child)
        self.assertEqual(self.delete_folder(tree).status_code, 204)
        self.assertEqual(self.restore_folder(tree).status_code, 200)
        fresh = self.upload("fresh.txt", b"new", folder=tree)
        usage = get_user_quota_usage(self.owner)

        self.assertEqual(self.delete_folder(tree).status_code, 204)
        response = self.restore_folder(tree)
        self.assertEqual(response.status_code, 400)
        self.assertIn("already been recovered once", response.json()["errors"][0])
        self.assertEqual(self.client.get("/api/folders/").json()["folders"], [])
        restored.refresh_from_db()
        fresh.refresh_from_db()
        self.assertIsNotNone(restored.deleted_at)
        self.assertIsNotNone(fresh.deleted_at)
        self.assertTrue(restored.has_been_restored)
        self.assertFalse(fresh.has_been_restored)
        self.assertEqual(get_user_quota_usage(self.owner), usage)

    def test_standalone_deleted_file_cannot_be_restored_through_hidden_folder(self):
        tree = create_folder(self.owner, "Tree")
        stored = self.upload("deleted.txt", b"keep", folder=tree)
        delete_file(self.owner, stored.pk)
        self.assertEqual(self.delete_folder(tree).status_code, 204)
        self.assertEqual(
            self.client.post(f"/api/files/{stored.pk}/restore/").status_code, 400
        )
        stored.refresh_from_db()
        self.assertFalse(stored.has_been_restored)
        self.assertEqual(self.restore_folder(tree).status_code, 200)
        self.assertEqual(
            self.client.post(f"/api/files/{stored.pk}/restore/").status_code, 200
        )

    def test_delete_commit_failure_keeps_active_tree_and_metadata(self):
        tree = create_folder(self.owner, "Tree")
        child = create_folder(self.owner, "Child", tree)
        stored = self.upload("keep.txt", b"keep", folder=child)
        folders_before = list(Folder.objects.values().order_by("pk"))
        files_before = list(File.objects.values().order_by("pk"))
        with patch.object(
            connection, "_commit", side_effect=OperationalError("commit failed")
        ):
            response = self.delete_folder(tree)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(list(Folder.objects.values().order_by("pk")), folders_before)
        self.assertEqual(list(File.objects.values().order_by("pk")), files_before)
        self.assertEqual(get_file_path(self.owner, stored).read_bytes(), b"keep")

    def test_restore_commit_failure_keeps_group_deleted_and_retryable(self):
        tree = create_folder(self.owner, "Tree")
        stored = self.upload("keep.txt", b"keep", folder=tree)
        self.assertEqual(self.delete_folder(tree).status_code, 204)
        folders_before = list(Folder.objects.values().order_by("pk"))
        files_before = list(File.objects.values().order_by("pk"))
        with patch.object(
            connection, "_commit", side_effect=OperationalError("commit failed")
        ):
            response = self.restore_folder(tree)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(list(Folder.objects.values().order_by("pk")), folders_before)
        self.assertEqual(list(File.objects.values().order_by("pk")), files_before)
        self.assertFalse(get_folder_path(self.owner).joinpath("Tree").exists())
        self.assertEqual(self.restore_folder(tree).status_code, 200)
        stored.refresh_from_db()
        self.assertTrue(stored.has_been_restored)
        self.assertEqual(get_file_path(self.owner, stored).read_bytes(), b"keep")

    def test_corrupt_group_content_leaves_every_file_deleted_and_unconsumed(self):
        tree = create_folder(self.owner, "Tree")
        first = self.upload("first.txt", b"first", folder=tree)
        second = self.upload("second.txt", b"second", folder=tree)
        self.assertEqual(self.delete_folder(tree).status_code, 204)
        retained = list(self.primary.rglob("second.txt"))
        self.assertEqual(len(retained), 1)
        retained[0].write_bytes(b"broken")
        self.assertEqual(self.restore_folder(tree).status_code, 400)
        for stored in (first, second):
            stored.refresh_from_db()
            self.assertIsNotNone(stored.deleted_at)
            self.assertFalse(stored.has_been_restored)
        self.assertFalse((get_folder_path(self.owner) / "Tree").exists())
        retained[0].write_bytes(b"second")
        self.assertEqual(self.restore_folder(tree).status_code, 200)
        for stored in (first, second):
            stored.refresh_from_db()
            self.assertTrue(stored.has_been_restored)

    def test_failed_create_reusing_deleted_name_removes_only_new_directory(self):
        tree = create_folder(self.owner, "Tree")
        child = create_folder(self.owner, "Empty", tree)
        self.assertEqual(self.delete_folder(tree).status_code, 204)
        retained_before = list(Folder.objects.values().order_by("pk"))
        commit = connection._commit
        failed = False

        def fail_first_commit():
            nonlocal failed
            if not failed:
                failed = True
                raise OperationalError("commit failed")
            return commit()

        with patch.object(connection, "_commit", side_effect=fail_first_commit):
            response = self.client.post(
                "/api/folders/", {"name": "Tree"}, content_type="application/json"
            )
        self.assertEqual(response.status_code, 503)
        self.assertTrue(failed)
        self.assertEqual(list(Folder.objects.values().order_by("pk")), retained_before)
        self.assertFalse((get_folder_path(self.owner) / "Tree").exists())
        self.assertEqual(self.restore_folder(tree).status_code, 200)
        self.assertTrue(get_folder_path(self.owner, child).is_dir())


class FolderConcurrencyTests(StorageTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_parallel_folder_renames_cannot_overwrite_destination(self):
        first = create_folder(self.owner, "First")
        second = create_folder(self.owner, "Second")
        self.upload("one.txt", b"one", folder=first)
        self.upload("two.txt", b"two", folder=second)
        barrier = Barrier(2)

        def rename(folder_id):
            from .services import rename_folder

            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    rename_folder(self.owner, folder_id, "Shared")
                    return "renamed"
                except ValidationError:
                    return "conflict"
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(rename, [first.pk, second.pk]))
        self.assertCountEqual(results, ["renamed", "conflict"])
        for folder, filename, content in (
            (first, "one.txt", b"one"),
            (second, "two.txt", b"two"),
        ):
            folder.refresh_from_db()
            self.assertEqual(
                (get_folder_path(self.owner, folder) / filename).read_bytes(), content
            )

    @skipUnlessDBFeature("has_select_for_update")
    def test_upload_racing_folder_delete_is_rejected_or_retained_with_group(self):
        from .services import delete_folder, upload_file

        tree = create_folder(self.owner, "Tree")
        barrier = Barrier(2)

        def operation(kind):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                if kind == "delete":
                    delete_folder(self.owner, tree.pk)
                    return None
                try:
                    return upload_file(
                        self.owner, SimpleUploadedFile("race.txt", b"race"), folder=tree
                    ).pk
                except ValidationError:
                    return None
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(operation, ["delete", "upload"]))
        tree.refresh_from_db()
        self.assertIsNotNone(tree.deleted_at)
        self.assertFalse(
            File.objects.filter(folder=tree, deleted_at__isnull=True).exists()
        )
        if results[1] is not None:
            stored = File.objects.get(pk=results[1])
            self.assertIsNotNone(stored.deleted_at)
            self.assertEqual(stored.deleted_with_id, tree.pk)


class DirectoryMovePrimitiveTests(SimpleTestCase):
    def test_existing_empty_destination_is_never_replaced(self):
        from .services import _rename_directory

        with TemporaryDirectory(prefix="arca-directory-move-") as directory:
            source = Path(directory) / "Source"
            destination = Path(directory) / "Destination"
            source.mkdir()
            destination.mkdir()
            original_inode = destination.stat().st_ino
            (source / "keep.txt").write_bytes(b"keep")
            with self.assertRaises(FileExistsError):
                _rename_directory(source, destination)
            self.assertEqual(destination.stat().st_ino, original_inode)
            self.assertEqual(list(destination.iterdir()), [])
            self.assertEqual((source / "keep.txt").read_bytes(), b"keep")

    def test_unsupported_platform_fails_without_moving_directories(self):
        from .services import _rename_directory

        with TemporaryDirectory(prefix="arca-directory-move-") as directory:
            source = Path(directory) / "Source"
            destination = Path(directory) / "Destination"
            source.mkdir()
            (source / "keep.txt").write_bytes(b"keep")
            with (
                patch("files.services.sys.platform", "unsupported"),
                self.assertRaises(OSError) as raised,
            ):
                _rename_directory(source, destination)
            self.assertEqual(raised.exception.errno, errno.ENOTSUP)
            self.assertEqual((source / "keep.txt").read_bytes(), b"keep")
            self.assertFalse(destination.exists())

    def test_windows_branch_propagates_collision_without_fallback(self):
        from .services import _rename_directory

        source = Path("Source")
        destination = Path("Destination")
        with (
            patch("files.services.os.name", "nt"),
            patch(
                "files.services.os.rename", side_effect=FileExistsError("occupied")
            ) as rename,
            patch("files.services.ctypes.CDLL") as native,
            self.assertRaises(FileExistsError),
        ):
            _rename_directory(source, destination)
        rename.assert_called_once_with(source, destination)
        native.assert_not_called()

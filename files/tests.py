import errno
import hashlib
import io
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any
from unittest.mock import patch
from zipfile import ZipFile

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import OperationalError, close_old_connections, connection
from django.test import Client, skipUnlessDBFeature
from django.test.client import BOUNDARY, MULTIPART_CONTENT, encode_multipart

from quotas.models import Quota
from storage.models import RedundantCopy
from storage.services import get_redundant_copy_paths, protect_file
from storage.test_utils import StorageTestCase
from versions.models import FileVersion

from .downloads import open_file_for_download
from .models import File, Folder
from .services import (
    create_folder,
    delete_file,
    get_deleted_file_path,
    get_file_path,
    move_file,
    rename_file,
    replace_file,
    restore_file,
    upload_file,
)


class FilesApiTests(StorageTestCase):
    def replace(self, file_id, content):
        return self.client.put(
            f"/api/files/{file_id}/content/",
            encode_multipart(
                BOUNDARY, {"file": SimpleUploadedFile("replacement.bin", content)}
            ),
            content_type=MULTIPART_CONTENT,
        )

    def test_complete_file_lifecycle(self):
        response = self.client.post(
            "/api/folders/", {"name": "Documents"}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 201)
        folder_id = response.json()["folder"]["id"]
        original = b"first content\n" * 2000
        uploaded = self.client.post(
            "/api/files/",
            {"file": SimpleUploadedFile("notes.txt", original), "folder_id": folder_id},
        )
        self.assertEqual(uploaded.status_code, 201)
        self.assertIsNone(uploaded.json()["warning"])
        file_id = uploaded.json()["file"]["id"]
        detail = self.client.get(f"/api/files/{file_id}/").json()["file"]
        self.assertTrue(detail["protection"]["is_protected"])
        self.assertEqual(detail["uploader"]["id"], self.owner.pk)
        self.assertEqual(detail["sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(
            self.read_download(self.client.get(f"/api/files/{file_id}/download/")),
            original,
        )
        newer = b"second content\n" * 2100
        self.assertEqual(self.replace(file_id, newer).status_code, 200)
        versions = self.client.get(f"/api/files/{file_id}/versions/").json()["versions"]
        self.assertEqual([item["version_number"] for item in versions], [2, 1])
        self.assertEqual(
            self.read_download(
                self.client.get(
                    f"/api/files/{file_id}/versions/{versions[-1]['id']}/download/"
                )
            ),
            original,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/files/{file_id}/",
                {"name": "renamed.txt"},
                content_type="application/json",
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/files/{file_id}/",
                {"folder_id": None},
                content_type="application/json",
            ).status_code,
            200,
        )
        self.assertEqual(
            (self.primary / f"user-{self.owner.pk}" / "renamed.txt").read_bytes(), newer
        )
        self.assertEqual(self.client.delete(f"/api/files/{file_id}/").status_code, 204)
        self.assertEqual(self.client.get("/api/files/").json()["files"], [])
        self.assertEqual(
            self.client.post(f"/api/files/{file_id}/restore/").status_code, 200
        )
        self.assertEqual(
            self.read_download(self.client.get(f"/api/files/{file_id}/download/")),
            newer,
        )
        self.assertEqual(self.client.delete(f"/api/files/{file_id}/").status_code, 204)
        self.assertEqual(
            self.client.post(f"/api/files/{file_id}/restore/").status_code, 400
        )

    def test_keep_both_and_reuse_deleted_filename(self):
        stored = self.upload("notes.txt", b"old")
        conflict = self.client.post(
            "/api/files/", {"file": SimpleUploadedFile("notes.txt", b"new")}
        )
        self.assertEqual(conflict.status_code, 400)
        both = self.client.post(
            "/api/files/",
            {
                "file": SimpleUploadedFile("notes.txt", b"new"),
                "conflict_action": "keep_both",
            },
        )
        self.assertEqual(both.status_code, 201)
        self.assertEqual(both.json()["file"]["name"], "notes (1).txt")
        delete_file(self.owner, stored.pk)
        response = self.client.post(
            "/api/files/", {"file": SimpleUploadedFile("notes.txt", b"reused")}
        )
        self.assertEqual(response.status_code, 201)
        self.assertNotEqual(response.json()["file"]["id"], stored.pk)
        with self.assertRaises(ValidationError):
            restore_file(self.owner, stored.pk)
        stored.refresh_from_db()
        self.assertFalse(stored.has_been_restored)
        self.assertEqual(get_deleted_file_path(self.owner, stored).read_bytes(), b"old")

    def test_search_sort_filter_and_folder_privacy(self):
        folder = create_folder(self.owner, "Documents")
        nested = self.upload("B-Report.txt", folder=folder)
        plain = self.upload("a-report.txt")
        protected = self.upload("c-other.txt")
        protect_file(self.owner, protected.pk)
        self.upload("report-private.txt", owner=self.other)
        response = self.client.get(
            "/api/files/",
            {"search": "REPORT", "folder_id": folder.pk, "ordering": "-name"},
        )
        self.assertEqual(
            [item["id"] for item in response.json()["files"]], [plain.pk, nested.pk]
        )
        all_files = self.client.get("/api/files/").json()["files"]
        self.assertEqual({item["id"] for item in all_files}, {plain.pk, protected.pk})
        unprotected = self.client.get(
            "/api/files/", {"protection": "unprotected"}
        ).json()["files"]
        self.assertEqual([item["id"] for item in unprotected], [plain.pk])
        detail = self.client.get(f"/api/files/{protected.pk}/").json()["file"]
        self.assertEqual(
            next(
                item["protection"] for item in all_files if item["id"] == protected.pk
            ),
            detail["protection"],
        )
        self.assertEqual(
            self.client.get("/api/files/", {"ordering": "sha256"}).status_code, 400
        )
        self.assertEqual(
            self.client.get("/api/files/", {"protection": "protected"}).status_code, 400
        )

    def test_all_folders_unprotected_only_includes_owned_active_files(self):
        folder = create_folder(self.owner, "Documents")
        nested = self.upload("nested-match.txt", folder=folder)
        root = self.upload("a-root.txt")
        deleted = self.upload("deleted.txt", folder=folder)
        delete_file(self.owner, deleted.pk)
        protected = self.upload("protected.txt", folder=folder)
        protect_file(self.owner, protected.pk)
        self.upload("private.txt", owner=self.other)
        params = {"protection": "unprotected", "all_folders": "true"}
        response = self.client.get("/api/files/", params)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [(file["id"], file["path"]) for file in response.json()["files"]],
            [(root.pk, "/a-root.txt"), (nested.pk, "/Documents/nested-match.txt")],
        )
        narrowed = self.client.get("/api/files/", {**params, "search": "match"})
        self.assertEqual([file["id"] for file in narrowed.json()["files"]], [nested.pk])
        for invalid in (
            {**params, "folder_id": folder.pk},
            {"all_folders": "true"},
            {**params, "all_folders": "yes"},
        ):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.client.get("/api/files/", invalid).status_code, 400)

    def test_folders_are_case_sensitive_and_breadcrumbs_work(self):
        upper = create_folder(self.owner, "Documents")
        lower = create_folder(self.owner, "documents")
        child = create_folder(self.owner, "Work", upper)
        self.assertNotEqual(upper.pk, lower.pk)
        response = self.client.get(f"/api/folders/{child.pk}/")
        self.assertEqual(
            [item["id"] for item in response.json()["folder"]["breadcrumbs"]],
            [upper.pk, child.pk],
        )
        with self.assertRaises(ValidationError):
            create_folder(self.owner, "Work", upper)
        self.assertEqual(
            self.client.get("/api/folders/", {"folder_id": upper.pk}).json()["folders"][
                0
            ]["id"],
            child.pk,
        )

    def test_folder_creation_rejects_active_filename_even_when_primary_is_missing(self):
        parent = create_folder(self.owner, "Documents")
        for folder in (None, parent):
            with self.subTest(parent_id=folder.pk if folder else None):
                stored = self.upload("notes.txt", b"retained metadata", folder=folder)
                primary = get_file_path(self.owner, stored)
                primary.unlink()
                response = self.client.post(
                    "/api/folders/",
                    {"name": "notes.txt", "parent_id": stored.folder_id},
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 400)
                self.assertFalse(
                    Folder.objects.filter(
                        owner=self.owner, parent=folder, name="notes.txt"
                    ).exists()
                )
                self.assertFalse(primary.exists())
                stored.refresh_from_db()
                self.assertIsNone(stored.deleted_at)

    def test_folder_creation_can_reuse_a_deleted_filename(self):
        stored = self.upload("notes.txt", b"deleted contents")
        delete_file(self.owner, stored.pk)
        retained = get_deleted_file_path(self.owner, stored)
        response = self.client.post(
            "/api/folders/", {"name": "notes.txt"}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(get_file_path(self.owner, stored).is_dir())
        self.assertEqual(retained.read_bytes(), b"deleted contents")
        self.assertEqual(
            self.client.post(f"/api/files/{stored.pk}/restore/").status_code, 400
        )
        stored.refresh_from_db()
        self.assertIsNotNone(stored.deleted_at)
        self.assertFalse(stored.has_been_restored)

    def test_restore_rejects_corrupt_retained_bytes_without_consuming_recovery(self):
        original = b"original retained bytes"
        for content in (b"X" + original[1:], original[:-1]):
            with self.subTest(content=content):
                stored = self.upload(f"deleted-{len(content)}.txt", original)
                delete_file(self.owner, stored.pk)
                retained = get_deleted_file_path(self.owner, stored)
                retained.write_bytes(content)
                metadata = File.objects.filter(pk=stored.pk).values().get()
                response = self.client.post(f"/api/files/{stored.pk}/restore/")
                self.assertEqual(response.status_code, 503)
                self.assertIn("error", response.json())
                self.assertEqual(
                    File.objects.filter(pk=stored.pk).values().get(), metadata
                )
                self.assertFalse(get_file_path(self.owner, stored).exists())
                self.assertEqual(retained.read_bytes(), content)
                retained.write_bytes(original)
                self.assertEqual(
                    self.client.post(f"/api/files/{stored.pk}/restore/").status_code,
                    200,
                )
                self.assertEqual(get_file_path(self.owner, stored).read_bytes(), original)

    def test_anonymous_requests_and_csrf_are_rejected(self):
        stored = self.upload()
        version_id = FileVersion.objects.get(file=stored).pk
        anonymous: Any = Client()
        for method, path in (
            ("get", "/api/files/"),
            ("post", "/api/files/"),
            ("get", "/api/folders/"),
            ("post", "/api/folders/"),
            ("get", f"/api/files/{stored.pk}/"),
            ("get", f"/api/files/{stored.pk}/download/"),
            ("put", f"/api/files/{stored.pk}/content/"),
            ("patch", f"/api/files/{stored.pk}/"),
            ("delete", f"/api/files/{stored.pk}/"),
            ("post", "/api/files/download/"),
            ("post", f"/api/files/{stored.pk}/restore/"),
            ("get", f"/api/files/{stored.pk}/versions/"),
            ("get", f"/api/files/{stored.pk}/versions/{version_id}/download/"),
        ):
            with self.subTest(method=method, path=path):
                self.assertEqual(getattr(anonymous, method)(path).status_code, 401)
        no_csrf: Any = Client(enforce_csrf_checks=True)
        no_csrf.force_login(self.owner)
        self.assertEqual(
            no_csrf.post(
                "/api/folders/", {"name": "blocked"}, content_type="application/json"
            ).status_code,
            403,
        )
        self.assertFalse(Folder.objects.filter(name="blocked").exists())
        self.assertEqual(
            no_csrf.post(
                "/api/files/", {"file": SimpleUploadedFile("blocked.txt", b"blocked")}
            ).status_code,
            403,
        )
        self.assertFalse(File.objects.filter(name="blocked.txt").exists())

    def test_other_users_cannot_read_change_or_recover_files(self):
        foreign = self.upload(owner=self.other)
        foreign_path = get_file_path(self.other, foreign)
        version = FileVersion.objects.get(file=foreign)
        for method, path, data in (
            ("get", f"/api/files/{foreign.pk}/", None),
            ("get", f"/api/files/{foreign.pk}/download/", None),
            ("patch", f"/api/files/{foreign.pk}/", {"name": "stolen.txt"}),
            ("delete", f"/api/files/{foreign.pk}/", None),
            ("post", "/api/files/download/", {"file_ids": [foreign.pk]}),
            ("post", f"/api/files/{foreign.pk}/restore/", None),
            ("get", f"/api/files/{foreign.pk}/versions/", None),
            ("get", f"/api/files/{foreign.pk}/versions/{version.pk}/download/", None),
        ):
            with self.subTest(method=method, path=path):
                self.assertEqual(
                    getattr(self.client, method)(
                        path, data=data, content_type="application/json"
                    ).status_code,
                    404,
                )
        self.assertEqual(self.replace(foreign.pk, b"stolen").status_code, 404)
        self.assertTrue(foreign_path.is_file())
        self.assertEqual(FileVersion.objects.filter(file=foreign).count(), 1)

    def test_invalid_json_ids_and_paths_do_not_change_storage(self):
        stored = self.upload()
        for changes in (
            {"folder_id": True},
            {"folder_id": -1},
            {"name": "../escape"},
            {"name": "x", "folder_id": None},
        ):
            with self.subTest(changes=changes):
                self.assertEqual(
                    self.client.patch(
                        f"/api/files/{stored.pk}/",
                        changes,
                        content_type="application/json",
                    ).status_code,
                    400,
                )
        self.assertEqual(
            self.client.post(
                "/api/folders/", b"{", content_type="application/json"
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/files/download/",
                {"file_ids": [True]},
                content_type="application/json",
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.get("/api/files/", {"folder_id": "-1"}).status_code, 400
        )
        self.assertEqual(
            get_file_path(self.owner, stored).read_bytes(), b"example\n" * 1000
        )

    def test_failed_backup_preserves_accepted_upload_and_reports_unprotected(self):
        with patch(
            "files.views.protect_file", side_effect=OSError(errno.ENOSPC, "full")
        ):
            response = self.client.post(
                "/api/files/", {"file": SimpleUploadedFile("accepted.txt", b"saved")}
            )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()["warning"])
        stored = File.objects.get(pk=response.json()["file"]["id"])
        self.assertEqual(get_file_path(self.owner, stored).read_bytes(), b"saved")
        self.assertFalse(
            self.client.get(f"/api/files/{stored.pk}/").json()["file"]["protection"][
                "is_protected"
            ]
        )

    def test_primary_capacity_failure_returns_507_without_partial_upload(self):
        with patch("storage.capacity.disk_usage") as usage:
            usage.return_value.free = 0
            response = self.client.post(
                "/api/files/", {"file": SimpleUploadedFile("full.txt", b"cannot fit")}
            )
        self.assertEqual(response.status_code, 507)
        self.assertFalse(File.objects.exists())
        self.assertFalse(list(self.primary.rglob(".arca-upload-*")))

    def test_database_failures_return_json_for_mutations(self):
        stored = self.upload()
        operations = (
            ("files.views.create_folder", "post", "/api/folders/", {"name": "new"}),
            ("files.views.upload_file", "post", "/api/files/", None),
            (
                "files.views.rename_file",
                "patch",
                f"/api/files/{stored.pk}/",
                {"name": "renamed"},
            ),
            ("files.views.delete_file", "delete", f"/api/files/{stored.pk}/", None),
            (
                "files.views.restore_file",
                "post",
                f"/api/files/{stored.pk}/restore/",
                None,
            ),
        )
        for target, method, path, data in operations:
            with (
                self.subTest(target=target),
                patch(target, side_effect=OperationalError("database unavailable")),
            ):
                if target.endswith("upload_file"):
                    response = self.client.post(
                        path, {"file": SimpleUploadedFile("new.txt", b"new")}
                    )
                else:
                    response = getattr(self.client, method)(
                        path, data=data, content_type="application/json"
                    )
                self.assertEqual(response.status_code, 503)
                self.assertIn("error", response.json())
                self.assertNotIn("database unavailable", response.content.decode())

    def test_temporary_disk_failure_during_upload_parsing_returns_507(self):
        with (
            patch(
                "django.core.files.uploadhandler.TemporaryFileUploadHandler.new_file",
                side_effect=OSError(errno.ENOSPC, "incoming disk full"),
            ),
            self.settings(FILE_UPLOAD_MAX_MEMORY_SIZE=0),
        ):
            response = self.client.post(
                "/api/files/", {"file": SimpleUploadedFile("new.txt", b"incoming")}
            )
        self.assertEqual(response.status_code, 507)
        self.assertFalse(File.objects.exists())

    def test_capacity_failure_mid_upload_removes_staging_bytes(self):
        incoming = SimpleUploadedFile("partial.txt", b"larger than declared")
        incoming.__dict__["size"] = 1
        with (
            patch(
                "storage.capacity.disk_usage",
                return_value=type("Usage", (), {"free": 2})(),
            ),
            self.assertRaises(OSError),
        ):
            upload_file(self.owner, incoming)
        self.assertFalse(File.objects.exists())
        self.assertFalse(list(self.primary.rglob(".arca-upload-*")))

    def test_zip_preserves_folder_paths_and_deduplicates_selected_ids(self):
        folder = create_folder(self.owner, "Documents")
        stored = self.upload("nested.txt", b"nested contents", folder=folder)
        protect_file(self.owner, stored.pk)
        response = self.client.post(
            "/api/files/download/",
            {"file_ids": [stored.pk, stored.pk]},
            content_type="application/json",
        )
        with ZipFile(io.BytesIO(self.read_download(response))) as archive:
            self.assertEqual(archive.namelist(), ["Documents/nested.txt"])
            self.assertEqual(archive.read("Documents/nested.txt"), b"nested contents")

    def test_missing_primary_downloads_do_not_trigger_recovery(self):
        for use_zip in (False, True):
            with self.subTest(use_zip=use_zip):
                stored = self.upload(f"missing-{use_zip}.txt")
                protect_file(self.owner, stored.pk)
                primary = get_file_path(self.owner, stored)
                primary.unlink()
                backup = get_redundant_copy_paths(stored)[1]
                backup_bytes = backup.read_bytes()
                record = RedundantCopy.objects.filter(file=stored).values().get()
                file_metadata = File.objects.filter(pk=stored.pk).values().get()
                version_count = FileVersion.objects.filter(file=stored).count()
                response = (
                    self.client.post(
                        "/api/files/download/",
                        {"file_ids": [stored.pk]},
                        content_type="application/json",
                    )
                    if use_zip
                    else self.client.get(f"/api/files/{stored.pk}/download/")
                )
                self.assertEqual(response.status_code, 503)
                self.assertFalse(response.streaming)
                self.assertFalse(primary.exists())
                self.assertEqual(backup.read_bytes(), backup_bytes)
                self.assertEqual(
                    RedundantCopy.objects.filter(file=stored).values().get(), record
                )
                self.assertEqual(
                    File.objects.filter(pk=stored.pk).values().get(), file_metadata
                )
                self.assertEqual(
                    FileVersion.objects.filter(file=stored).count(), version_count
                )
                self.assertFalse(list(self.primary.rglob(".arca-recover-*")))

    def test_missing_primary_download_does_not_verify_or_modify_backup(self):
        for use_zip in (False, True):
            with self.subTest(use_zip=use_zip):
                stored = self.upload(f"raw-{use_zip}.bin", os.urandom(40000))
                protect_file(self.owner, stored.pk)
                get_file_path(self.owner, stored).unlink()
                backup = get_redundant_copy_paths(stored)[1]
                corrupt = bytearray(backup.read_bytes())
                corrupt[0] ^= 1
                backup.write_bytes(corrupt)
                record = RedundantCopy.objects.filter(file=stored).values().get()
                response = (
                    self.client.post(
                        "/api/files/download/",
                        {"file_ids": [stored.pk]},
                        content_type="application/json",
                    )
                    if use_zip
                    else self.client.get(f"/api/files/{stored.pk}/download/")
                )
                self.assertEqual(response.status_code, 503)
                self.assertFalse(get_file_path(self.owner, stored).exists())
                self.assertEqual(
                    RedundantCopy.objects.filter(file=stored).values().get(), record
                )
                self.assertEqual(backup.read_bytes(), bytes(corrupt))

    def test_download_pins_open_bytes_across_replacement(self):
        original = b"old current\n" * 500
        stored = self.upload(content=original)
        response = self.client.get(f"/api/files/{stored.pk}/download/")
        self.assertFalse(connection.in_atomic_block)
        replace_file(self.owner, stored.pk, SimpleUploadedFile("new", b"new contents"))
        self.assertEqual(self.read_download(response), original)

    def test_current_and_zip_downloads_reject_truncated_primary_bytes(self):
        original = b"complete contents"
        stored = self.upload("truncated.txt", original)
        protect_file(self.owner, stored.pk)
        primary = get_file_path(self.owner, stored)
        backup = get_redundant_copy_paths(stored)[1]
        backup_bytes = backup.read_bytes()
        protection = RedundantCopy.objects.filter(file=stored).values().get()
        primary.write_bytes(original[:4])

        for use_zip in (False, True):
            with self.subTest(use_zip=use_zip):
                response = (
                    self.client.post(
                        "/api/files/download/",
                        {"file_ids": [stored.pk]},
                        content_type="application/json",
                    )
                    if use_zip
                    else self.client.get(f"/api/files/{stored.pk}/download/")
                )
                try:
                    self.assertEqual(response.status_code, 503)
                    self.assertIn("error", response.json())
                    self.assertFalse(response.streaming)
                finally:
                    response.close()

        stored.refresh_from_db()
        self.assertEqual(stored.size_bytes, len(original))
        self.assertEqual(primary.read_bytes(), original[:4])
        self.assertEqual(backup.read_bytes(), backup_bytes)
        self.assertEqual(
            RedundantCopy.objects.filter(file=stored).values().get(), protection
        )

    def test_download_closes_handle_when_commit_fails(self):
        stored = self.upload()
        opened = []
        source = get_file_path(self.owner, stored)
        path_open = type(source).open

        def tracking_open(path, *args, **kwargs):
            handle = path_open(path, *args, **kwargs)
            if path == source:
                opened.append(handle)
            return handle

        with (
            patch.object(type(source), "open", tracking_open),
            patch.object(
                connection, "_commit", side_effect=OperationalError("commit failed")
            ),
            self.assertRaises(OperationalError),
        ):
            open_file_for_download(self.owner, stored.pk)
        self.assertTrue(opened)
        self.assertTrue(all(handle.closed for handle in opened))

    def test_rename_and_move_preserve_history_and_backup_paths(self):
        stored = self.upload()
        protect_file(self.owner, stored.pk)
        original_copy = get_redundant_copy_paths(stored)[1]
        versions = list(
            FileVersion.objects.filter(file=stored).values_list("pk", flat=True)
        )
        rename_file(self.owner, stored.pk, "renamed.txt")
        folder = create_folder(self.owner, "Destination")
        moved = move_file(self.owner, stored.pk, folder.pk)
        self.assertEqual(
            get_file_path(self.owner, moved).read_bytes(), b"example\n" * 1000
        )
        self.assertEqual(get_redundant_copy_paths(moved)[1], original_copy)
        self.assertTrue(original_copy.is_file())
        self.assertEqual(
            list(FileVersion.objects.filter(file=stored).values_list("pk", flat=True)),
            versions,
        )

    def test_symlink_destination_is_rejected(self):
        folder = create_folder(self.owner, "Destination")
        path = self.primary / f"user-{self.owner.pk}" / "Destination"
        path.rmdir()
        path.symlink_to(self.incoming, target_is_directory=True)
        with self.assertRaises(ValidationError):
            upload_file(
                self.owner, SimpleUploadedFile("escape.txt", b"secret"), folder=folder
            )
        self.assertFalse((self.incoming / "escape.txt").exists())

    @skipUnlessDBFeature("has_select_for_update")
    def test_parallel_keep_both_uploads_choose_distinct_names(self):
        start = Barrier(2)
        owner_id = self.owner.pk

        def upload_together():
            close_old_connections()
            try:
                owner = get_user_model().objects.get(pk=owner_id)
                start.wait(timeout=10)
                return upload_file(
                    owner, SimpleUploadedFile("same.txt", b"contents"), keep_both=True
                ).name
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: upload_together(), range(2)))
        self.assertEqual(set(results), {"same.txt", "same (1).txt"})

    def test_quota_blocks_upload_and_replacement_without_changing_retained_file(self):
        stored = self.upload("quota.txt", b"original")
        Quota.objects.filter(user=self.owner).update(quota_bytes=10)

        upload_response = self.client.post(
            "/api/files/",
            {"file": SimpleUploadedFile("extra.txt", b"new")},
        )
        self.assertEqual(upload_response.status_code, 400)
        self.assertEqual(
            upload_response.json(),
            {"code": "quota_exceeded", "detail": "User quota exceeded."},
        )

        replace_response = self.replace(stored.pk, b"new")
        self.assertEqual(replace_response.status_code, 400)
        self.assertEqual(
            replace_response.json(),
            {"code": "quota_exceeded", "detail": "User quota exceeded."},
        )

        self.assertEqual(File.objects.filter(owner=self.owner).count(), 1)
        self.assertEqual(FileVersion.objects.filter(file=stored).count(), 1)
        self.assertEqual(get_file_path(self.owner, stored).read_bytes(), b"original")

    def test_missing_quota_returns_actionable_error_without_saving_upload(self):
        Quota.objects.filter(user=self.owner).delete()
        response = self.client.post(
            "/api/files/", {"file": SimpleUploadedFile("missing-quota.txt", b"content")}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "quota_not_configured")
        self.assertFalse(File.objects.filter(owner=self.owner).exists())

    def storage_bytes(self):
        return {
            path.relative_to(self.root): path.read_bytes()
            for path in self.root.rglob("*")
            if path.is_file()
        }

    def test_upload_at_exact_quota_then_reject_one_more_byte(self):
        Quota.objects.filter(user=self.owner).update(quota_bytes=8)
        response = self.client.post(
            "/api/files/", {"file": SimpleUploadedFile("exact.txt", b"12345678")}
        )
        self.assertEqual(response.status_code, 201)
        before = self.storage_bytes()
        denied = self.client.post(
            "/api/files/", {"file": SimpleUploadedFile("over.txt", b"x")}
        )
        self.assertEqual(denied.status_code, 400)
        self.assertEqual(denied.json()["code"], "quota_exceeded")
        self.assertEqual(self.storage_bytes(), before)
        self.assertEqual(File.objects.filter(owner=self.owner).count(), 1)
        self.assertEqual(FileVersion.objects.filter(file__owner=self.owner).count(), 1)
        self.assertEqual(
            self.client.get("/api/me/quota/").json(),
            {"limit_bytes": 8, "used_bytes": 8, "remaining_bytes": 0},
        )

    def test_replacement_at_exact_quota_preserves_history_on_later_denial(self):
        stored = self.upload("exact.txt", b"original")
        Quota.objects.filter(user=self.owner).update(quota_bytes=11)
        self.assertEqual(self.replace(stored.pk, b"new").status_code, 200)
        stored.refresh_from_db()
        before = self.storage_bytes()
        metadata = (stored.size_bytes, stored.sha256, stored.updated_at)
        versions = list(FileVersion.objects.filter(file=stored).values())

        denied = self.replace(stored.pk, b"x")
        self.assertEqual(denied.status_code, 400)
        self.assertEqual(denied.json()["code"], "quota_exceeded")
        stored.refresh_from_db()
        self.assertEqual((stored.size_bytes, stored.sha256, stored.updated_at), metadata)
        self.assertEqual(list(FileVersion.objects.filter(file=stored).values()), versions)
        self.assertEqual(self.storage_bytes(), before)
        self.assertEqual(get_file_path(self.owner, stored).read_bytes(), b"new")
        oldest = FileVersion.objects.get(file=stored, version_number=1)
        self.assertEqual(
            self.read_download(self.client.get(
                f"/api/files/{stored.pk}/versions/{oldest.pk}/download/"
            )),
            b"original",
        )
        self.assertEqual(self.client.get("/api/me/quota/").json()["used_bytes"], 11)

    def test_missing_quota_replacement_keeps_original_and_history(self):
        stored = self.upload("configured-before.txt", b"original")
        Quota.objects.filter(user=self.owner).delete()
        before = self.storage_bytes()
        versions = list(FileVersion.objects.filter(file=stored).values())
        denied = self.replace(stored.pk, b"new")
        self.assertEqual(denied.status_code, 400)
        self.assertEqual(denied.json()["code"], "quota_not_configured")
        self.assertEqual(self.storage_bytes(), before)
        self.assertEqual(list(FileVersion.objects.filter(file=stored).values()), versions)
        stored.refresh_from_db()
        self.assertEqual(stored.size_bytes, 8)
        self.assertEqual(get_file_path(self.owner, stored).read_bytes(), b"original")

    def test_delete_and_restore_do_not_release_or_double_count_retained_usage(self):
        stored = self.upload("retained.txt", b"original")
        self.assertEqual(self.replace(stored.pk, b"new").status_code, 200)
        Quota.objects.filter(user=self.owner).update(quota_bytes=11)
        for action in ("delete", "restore", "delete"):
            with self.subTest(action=action):
                if action == "delete":
                    self.assertEqual(self.client.delete(f"/api/files/{stored.pk}/").status_code, 204)
                else:
                    self.assertEqual(self.client.post(f"/api/files/{stored.pk}/restore/").status_code, 200)
                self.assertEqual(
                    self.client.get("/api/me/quota/").json(),
                    {"limit_bytes": 11, "used_bytes": 11, "remaining_bytes": 0},
                )
                denied = self.client.post(
                    "/api/files/", {"file": SimpleUploadedFile("extra.txt", b"x")}
                )
                self.assertEqual(denied.status_code, 400)
                self.assertEqual(denied.json()["code"], "quota_exceeded")
        self.assertEqual(FileVersion.objects.filter(file=stored).count(), 2)

    @skipUnlessDBFeature("has_select_for_update")
    def test_parallel_uploads_cannot_spend_the_same_remaining_quota(self):
        Quota.objects.filter(user=self.owner).update(quota_bytes=8)
        start = Barrier(2)
        owner_id = self.owner.pk

        def upload_together(index):
            close_old_connections()
            try:
                owner = get_user_model().objects.get(pk=owner_id)
                start.wait(timeout=10)
                try:
                    upload_file(owner, SimpleUploadedFile(f"parallel-{index}.txt", b"12345678"))
                    return "saved"
                except ValidationError as error:
                    return error.code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(upload_together, range(2)))
        self.assertCountEqual(results, ["saved", "quota_exceeded"])
        self.assertEqual(File.objects.filter(owner=self.owner).count(), 1)
        self.assertEqual(FileVersion.objects.filter(file__owner=self.owner).count(), 1)
        self.assertFalse(list(self.primary.rglob(".arca-upload-*")))
        saved = File.objects.get(owner=self.owner)
        self.assertEqual(get_file_path(self.owner, saved).read_bytes(), b"12345678")

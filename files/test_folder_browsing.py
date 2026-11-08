from unittest.mock import patch

from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, connection

from storage.models import RedundantCopy
from storage.services import protect_file
from storage.test_utils import StorageTestCase

from .models import Folder
from .services import create_folder, delete_file


class FolderBrowsingTests(StorageTestCase):
    def test_empty_root_has_only_home_and_empty_content_arrays(self):
        with patch("files.views.get_folder_breadcrumbs") as get_breadcrumbs:
            response = self.client.get("/api/folders/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "breadcrumbs": [{"id": None, "name": "Home"}],
                "folders": [],
                "files": [],
            },
        )
        get_breadcrumbs.assert_not_called()

    def test_root_and_selected_folder_include_only_immediate_owned_contents(self):
        documents = create_folder(self.owner, "Documents")
        reports = create_folder(self.owner, "Reports")
        work = create_folder(self.owner, "Work", documents)
        create_folder(self.owner, "Archive", work)
        root_file = self.upload("root.txt")
        nested_file = self.upload("notes.txt", folder=documents)
        self.upload("grandchild.txt", folder=work)
        for folder in (None, documents):
            deleted = self.upload("deleted.txt", folder=folder)
            delete_file(self.owner, deleted.pk)
        private = create_folder(self.other, "Private")
        self.upload("secret-root.txt", owner=self.other)
        self.upload("secret-nested.txt", owner=self.other, folder=private)

        for query, expected_folders, expected_file, expected_path in (
            ({}, [documents, reports], root_file, "/root.txt"),
            (
                {"folder_id": documents.pk},
                [work],
                nested_file,
                "/Documents/notes.txt",
            ),
        ):
            with self.subTest(query=query):
                response = self.client.get("/api/folders/", query)
                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertEqual(set(body), {"breadcrumbs", "folders", "files"})
                expected_breadcrumbs = [{"id": None, "name": "Home"}]
                if query:
                    expected_breadcrumbs.append(
                        {"id": documents.pk, "name": "Documents"}
                    )
                self.assertEqual(body["breadcrumbs"], expected_breadcrumbs)
                self.assertEqual(
                    body["folders"],
                    [
                        {
                            "id": folder.pk,
                            "name": folder.name,
                            "parent_id": folder.parent_id,
                            "path": (
                                f"/Documents/{folder.name}"
                                if folder.parent_id is not None
                                else f"/{folder.name}"
                            ),
                        }
                        for folder in expected_folders
                    ],
                )
                self.assertEqual(
                    [item["id"] for item in body["files"]], [expected_file.pk]
                )
                self.assertEqual(body["files"][0]["path"], expected_path)
                self.assertEqual(body["files"][0]["folder_id"], expected_file.folder_id)
                self.assertNotIn("Private", response.content.decode())
                self.assertNotIn("secret", response.content.decode())

    def test_empty_existing_folder_and_file_only_leaf_include_current_breadcrumb(self):
        folder = create_folder(self.owner, "Empty")
        query = {"folder_id": folder.pk}
        empty = self.client.get("/api/folders/", query)
        self.assertEqual(empty.status_code, 200)
        breadcrumbs = [
            {"id": None, "name": "Home"},
            {"id": folder.pk, "name": "Empty"},
        ]
        self.assertEqual(
            empty.json(), {"breadcrumbs": breadcrumbs, "folders": [], "files": []}
        )

        stored = self.upload("leaf.txt", folder=folder)
        leaf = self.client.get("/api/folders/", query)
        self.assertEqual(leaf.status_code, 200)
        self.assertEqual(leaf.json()["breadcrumbs"], breadcrumbs)
        self.assertEqual(leaf.json()["folders"], [])
        self.assertEqual([item["id"] for item in leaf.json()["files"]], [stored.pk])

    def test_deep_unicode_breadcrumbs_preserve_order_ids_and_current_once(self):
        parent = None
        expected = []
        names = ["Home", "Documents", "documents", "資料", "Résumé 2026"]
        names += [f"Level {number}" for number in range(12)]
        for name in names:
            parent = create_folder(self.owner, name, parent)
            expected.append({"id": parent.pk, "name": name})
        assert parent is not None

        response = self.client.get("/api/folders/", {"folder_id": parent.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "breadcrumbs": [{"id": None, "name": "Home"}, *expected],
                "folders": [],
                "files": [],
            },
        )
        self.assertEqual(
            sum(item["id"] == parent.pk for item in response.json()["breadcrumbs"]), 1
        )

        detail = self.client.get(f"/api/folders/{parent.pk}/")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(
            detail.json(),
            {
                "folder": {
                    "id": parent.pk,
                    "name": parent.name,
                    "parent_id": parent.parent_id,
                    "path": "/" + "/".join(names),
                    "breadcrumbs": expected,
                }
            },
        )

    def test_invalid_missing_and_foreign_folder_ids_do_not_return_root(self):
        self.upload("root.txt")
        private = create_folder(self.other, "Private")
        self.upload("secret.txt", owner=self.other, folder=private)
        for folder_id in ("", "0", "-1", "1.5", "true", "null", " "):
            with self.subTest(folder_id=folder_id):
                response = self.client.get("/api/folders/", {"folder_id": folder_id})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(set(response.json()), {"error"})

        for folder_id in (999999, private.pk):
            with self.subTest(folder_id=folder_id):
                response = self.client.get("/api/folders/", {"folder_id": folder_id})
                self.assertEqual(response.status_code, 404)
                self.assertEqual(set(response.json()), {"errors"})
                self.assertIn("folder_id", response.json()["errors"])
                for name in ("root.txt", "Private", "secret.txt"):
                    self.assertNotIn(name, response.content.decode())

    def test_empty_folder_with_foreign_ancestor_does_not_leak_breadcrumbs(self):
        private = create_folder(self.other, "Private")
        parent = create_folder(self.owner, "Documents")
        child = create_folder(self.owner, "Empty", parent)
        Folder.objects.filter(pk=parent.pk).update(parent=private)

        response = self.client.get("/api/folders/", {"folder_id": child.pk})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json(),
            {"errors": {"folder_id": ["Folder not found in your storage."]}},
        )

    def test_empty_folder_with_ancestor_cycle_returns_no_partial_breadcrumbs(self):
        parent = create_folder(self.owner, "Documents")
        child = create_folder(self.owner, "Empty", parent)
        Folder.objects.filter(pk=parent.pk).update(parent=child)

        response = self.client.get("/api/folders/", {"folder_id": child.pk})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json(),
            {"errors": {"folder_id": ["This folder's location is invalid."]}},
        )

    def test_empty_folder_with_missing_ancestor_returns_no_partial_breadcrumbs(self):
        parent = create_folder(self.owner, "Documents")
        child = create_folder(self.owner, "Empty", parent)
        with connection.constraint_checks_disabled():
            Folder.objects.filter(pk=parent.pk).update(parent_id=999999)
            try:
                response = self.client.get("/api/folders/", {"folder_id": child.pk})
            finally:
                Folder.objects.filter(pk=parent.pk).update(parent=None)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json(),
            {"errors": {"folder_id": ["Folder not found in your storage."]}},
        )

    def test_breadcrumb_service_failures_return_no_partial_contents(self):
        folder = create_folder(self.owner, "Documents")
        create_folder(self.owner, "Work", folder)
        self.upload("notes.txt", folder=folder)
        for error, status, message in (
            (
                DatabaseError("unavailable"),
                503,
                "The folder contents are temporarily unavailable.",
            ),
            (
                ValueError("invalid"),
                503,
                "The folder contents are temporarily unavailable.",
            ),
            (PermissionDenied("private"), 403, "Forbidden Access"),
        ):
            with self.subTest(error=type(error).__name__):
                with patch("files.views.get_folder_breadcrumbs", side_effect=error):
                    response = self.client.get(
                        "/api/folders/", {"folder_id": folder.pk}
                    )
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json(), {"error": message})

    def test_legacy_parent_id_is_rejected_even_with_folder_id(self):
        folder = create_folder(self.owner, "Documents")
        self.upload("root.txt")
        for query in (
            {"parent_id": folder.pk},
            {"parent_id": ""},
            {"parent_id": folder.pk, "folder_id": folder.pk},
        ):
            with self.subTest(query=query):
                response = self.client.get("/api/folders/", query)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.json(),
                    {"error": "Use folder_id instead of parent_id to browse a folder."},
                )

    def test_file_metadata_and_protection_match_existing_file_listing(self):
        folder = create_folder(self.owner, "Documents")
        for selected in (None, folder):
            for status in ("verified", "pending", "failed", "missing"):
                stored = self.upload(f"{status}.txt", folder=selected)
                if status != "missing":
                    protect_file(self.owner, stored.pk)
                    RedundantCopy.objects.filter(file=stored).update(
                        verification_status=status
                    )
            query = {"folder_id": selected.pk} if selected is not None else {}
            browsing = self.client.get("/api/folders/", query)
            files = self.client.get("/api/files/", query)
            self.assertEqual(browsing.status_code, 200)
            self.assertEqual(files.status_code, 200)
            self.assertEqual(browsing.json()["files"], files.json()["files"])
            self.assertEqual(
                {
                    item["protection"]["verification_status"]
                    for item in files.json()["files"]
                },
                {"verified", "pending", "failed", "missing"},
            )

    def test_file_listing_failure_does_not_return_partial_folder_contents(self):
        create_folder(self.owner, "Documents")
        with patch("files.views.list_files", side_effect=DatabaseError("unavailable")):
            response = self.client.get("/api/folders/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(set(response.json()), {"error"})

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test.client import BOUNDARY, MULTIPART_CONTENT, encode_multipart

from storage.test_utils import StorageTestCase

from .models import Folder
from .services import create_folder


class ResponseLocationTests(StorageTestCase):
    def assert_listing(self, response, *keys):
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), set(keys))

    def test_root_and_child_listings_have_only_the_result_arrays(self):
        for endpoint, keys in (
            ("/api/folders/", ("breadcrumbs", "folders", "files")),
            ("/api/files/", ("files",)),
        ):
            with self.subTest(endpoint=endpoint):
                response = self.client.get(endpoint)
                self.assert_listing(response, *keys)
                expected = {key: [] for key in keys}
                if endpoint == "/api/folders/":
                    expected["breadcrumbs"] = [{"id": None, "name": "Home"}]
                self.assertEqual(response.json(), expected)

        created = self.client.post(
            "/api/folders/", {"name": "Documents"}, content_type="application/json"
        )
        self.assertEqual(created.status_code, 201)
        folder = created.json()["folder"]
        self.assertEqual(folder["path"], "/Documents")
        self.assertIsNone(folder["parent_id"])
        root = self.client.get("/api/folders/")
        self.assert_listing(root, "breadcrumbs", "folders", "files")
        self.assertEqual(root.json()["folders"], [folder])
        for endpoint, keys in (
            ("/api/folders/", ("breadcrumbs", "folders", "files")),
            ("/api/files/", ("files",)),
        ):
            with self.subTest(endpoint=endpoint):
                child = self.client.get(endpoint, {"folder_id": folder["id"]})
                self.assert_listing(child, *keys)
                expected = {key: [] for key in keys}
                if endpoint == "/api/folders/":
                    expected["breadcrumbs"] = [
                        {"id": None, "name": "Home"},
                        {"id": folder["id"], "name": "Documents"},
                    ]
                self.assertEqual(child.json(), expected)

    def test_deep_paths_preserve_names_and_do_not_include_disk_locations(self):
        parent = None
        names = [f"Level {number}" for number in range(15)] + ["資料", "documents"]
        for name in names:
            parent = create_folder(self.owner, name, parent)
        assert parent is not None
        expected_folder_path = "/" + "/".join(names)
        stored = self.upload("Report.txt", folder=parent)
        expected_file_path = f"{expected_folder_path}/Report.txt"

        folder_detail = self.client.get(f"/api/folders/{parent.pk}/")
        self.assertEqual(folder_detail.status_code, 200)
        self.assertEqual(folder_detail.json()["folder"]["path"], expected_folder_path)
        self.assertEqual(
            [item["name"] for item in folder_detail.json()["folder"]["breadcrumbs"]],
            names,
        )
        listing = self.client.get("/api/files/", {"folder_id": parent.pk})
        self.assert_listing(listing, "files")
        detail = self.client.get(f"/api/files/{stored.pk}/")
        history = self.client.get(f"/api/files/{stored.pk}/versions/")
        for response, item in (
            (listing, listing.json()["files"][0]),
            (detail, detail.json()["file"]),
            (history, history.json()["file"]),
        ):
            with self.subTest(endpoint=response.request["PATH_INFO"]):
                self.assertEqual(response.status_code, 200)
                self.assertEqual(item["path"], expected_file_path)
                self.assertEqual(item["folder_id"], parent.pk)
                self.assertNotIn(str(self.primary), response.content.decode())
                self.assertNotIn(f"user-{self.owner.pk}", response.content.decode())

    def test_child_folder_creation_and_listing_show_full_path(self):
        parent = create_folder(self.owner, "Documents")
        created = self.client.post(
            "/api/folders/",
            {"name": "Work", "parent_id": parent.pk},
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 201)
        folder = created.json()["folder"]
        self.assertEqual(folder["path"], "/Documents/Work")
        self.assertEqual(folder["parent_id"], parent.pk)
        listing = self.client.get("/api/folders/", {"folder_id": parent.pk})
        self.assert_listing(listing, "breadcrumbs", "folders", "files")
        self.assertEqual(listing.json()["folders"], [folder])

    def test_global_search_preserves_each_results_path_without_extra_metadata(self):
        folder = create_folder(self.owner, "Documents")
        other_folder = create_folder(self.other, "Private")
        root_file = self.upload("root-report.txt")
        nested_file = self.upload("nested-report.txt", folder=folder)
        self.upload("private-report.txt", owner=self.other, folder=other_folder)
        expected = {
            root_file.pk: "/root-report.txt",
            nested_file.pk: "/Documents/nested-report.txt",
        }
        # A nonblank search has always ignored the selected folder, even unknown IDs.
        for selected in (None, folder.pk, other_folder.pk, 999999):
            with self.subTest(folder_id=selected):
                query: dict[str, str | int] = {"search": " RePoRt "}
                if selected is not None:
                    query["folder_id"] = selected
                response = self.client.get("/api/files/", query)
                self.assert_listing(response, "files")
                self.assertEqual(
                    {item["id"]: item["path"] for item in response.json()["files"]},
                    expected,
                )
        empty = self.client.get("/api/files/", {"search": "missing filename"})
        self.assertEqual(empty.json(), {"files": []})
        whitespace = self.client.get("/api/files/", {"search": "  "})
        self.assert_listing(whitespace, "files")
        self.assertEqual(
            [item["id"] for item in whitespace.json()["files"]], [root_file.pk]
        )

    def test_file_mutation_responses_follow_current_location(self):
        folder = create_folder(self.owner, "Documents")
        uploaded = self.client.post(
            "/api/files/",
            {"folder_id": folder.pk, "file": SimpleUploadedFile("notes.txt", b"first")},
        )
        self.assertEqual(uploaded.status_code, 201)
        self.assertEqual(uploaded.json()["file"]["path"], "/Documents/notes.txt")
        file_id = uploaded.json()["file"]["id"]
        replaced = self.client.put(
            f"/api/files/{file_id}/content/",
            encode_multipart(
                BOUNDARY, {"file": SimpleUploadedFile("replacement.txt", b"second")}
            ),
            content_type=MULTIPART_CONTENT,
        )
        self.assertEqual(replaced.status_code, 200)
        self.assertEqual(replaced.json()["file"]["path"], "/Documents/notes.txt")
        renamed = self.client.patch(
            f"/api/files/{file_id}/",
            {"name": "renamed.txt"},
            content_type="application/json",
        )
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(renamed.json()["file"]["path"], "/Documents/renamed.txt")
        moved = self.client.patch(
            f"/api/files/{file_id}/",
            {"folder_id": None},
            content_type="application/json",
        )
        self.assertEqual(moved.status_code, 200)
        self.assertIsNone(moved.json()["file"]["folder_id"])
        self.assertEqual(moved.json()["file"]["path"], "/renamed.txt")
        deleted = self.client.delete(f"/api/files/{file_id}/")
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(deleted.content, b"")
        restored = self.client.post(f"/api/files/{file_id}/restore/")
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(restored.json()["file"]["path"], "/renamed.txt")

    def test_unauthorized_ids_do_not_return_display_locations(self):
        folder = create_folder(self.other, "Private")
        stored = self.upload("secret.txt", owner=self.other, folder=folder)
        requests = (
            ("/api/folders/", {"folder_id": folder.pk}),
            (f"/api/folders/{folder.pk}/", {}),
            ("/api/files/", {"folder_id": folder.pk}),
            (f"/api/files/{stored.pk}/", {}),
            (f"/api/files/{stored.pk}/versions/", {}),
        )
        for endpoint, query in requests:
            with self.subTest(endpoint=endpoint):
                response = self.client.get(endpoint, query)
                self.assertEqual(response.status_code, 404)
                self.assertNotIn("folder", response.json())
                self.assertNotIn("file", response.json())
                self.assertNotIn("Private", response.content.decode())
                self.assertNotIn("secret", response.content.decode())

    def test_invalid_metadata_cannot_leak_another_owners_ancestor(self):
        private = create_folder(self.other, "Private")
        folder = create_folder(self.owner, "Documents")
        stored = self.upload(folder=folder)
        Folder.objects.filter(pk=folder.pk).update(parent=private)
        for endpoint, query in (
            (f"/api/folders/{folder.pk}/", {}),
            ("/api/folders/", {"folder_id": folder.pk}),
            ("/api/files/", {"folder_id": folder.pk}),
            (f"/api/files/{stored.pk}/", {}),
            (f"/api/files/{stored.pk}/versions/", {}),
        ):
            with self.subTest(endpoint=endpoint):
                response = self.client.get(endpoint, query)
                self.assertEqual(response.status_code, 404)
                self.assertNotIn("Private", response.content.decode())

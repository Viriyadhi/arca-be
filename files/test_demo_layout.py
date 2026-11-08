# unittest initializes fixtures in setUp, rather than __init__.
# pyright: reportUninitializedInstanceVariable=false

from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError

from files.management.commands.seed_demo import ROOT_NAME
from files.models import File, Folder
from files.services import create_folder, get_file_path, get_folder_path, replace_file
from storage.models import RedundantCopy
from storage.services import protect_file
from storage.test_utils import StorageTestCase
from versions.models import FileVersion


class DemoLayoutTests(StorageTestCase):
    def setUp(self):
        super().setUp()
        self.demo = create_folder(self.owner, ROOT_NAME)
        self.folders = [
            create_folder(self.owner, name, parent=self.demo)
            for name in ("Documents", "Reports", "Examples")
        ]
        self.document = self.upload(
            "notes.txt", b"original notes", folder=self.folders[0]
        )
        self.document = replace_file(
            self.owner,
            self.document.pk,
            SimpleUploadedFile("notes.txt", b"updated notes"),
        )
        protect_file(self.owner, self.document.pk)

    def flatten(self):
        output = StringIO()
        with patch(
            "files.management.commands.flatten_demo_folders.validate_local_environment"
        ):
            call_command(
                "flatten_demo_folders", username=self.owner.username, stdout=output
            )
        return output.getvalue()

    def test_existing_folders_move_without_reassigning_ids_or_versions(self):
        folder_ids = list(Folder.objects.order_by("pk").values_list("pk", flat=True))
        versions = list(FileVersion.objects.values())
        copies = list(RedundantCopy.objects.values())
        secondary_bytes = {
            path.relative_to(self.secondary): path.read_bytes()
            for path in self.secondary.rglob("*")
            if path.is_file()
        }
        before = get_file_path(self.owner, self.document).read_bytes()
        nested = create_folder(self.owner, "Semester One", parent=self.folders[0])
        nested_file = self.upload("assignment.txt", b"nested content", folder=nested)
        self.assertIn("Moved 3 demo folders", self.flatten())
        self.document.refresh_from_db()
        nested_file.refresh_from_db()
        self.assertEqual(get_file_path(self.owner, self.document).read_bytes(), before)
        self.assertEqual(
            get_file_path(self.owner, nested_file).read_bytes(), b"nested content"
        )
        for folder in self.folders:
            folder.refresh_from_db()
            self.assertIsNone(folder.parent_id)
            self.assertTrue(get_folder_path(self.owner, folder).is_dir())
        self.assertEqual(
            list(
                Folder.objects.filter(pk__in=folder_ids)
                .order_by("pk")
                .values_list("pk", flat=True)
            ),
            folder_ids,
        )
        self.assertEqual(
            list(FileVersion.objects.filter(file=self.document).values()), versions
        )
        self.assertEqual(list(RedundantCopy.objects.values()), copies)
        self.assertEqual(
            {
                path.relative_to(self.secondary): path.read_bytes()
                for path in self.secondary.rglob("*")
                if path.is_file()
            },
            secondary_bytes,
        )
        old_version = FileVersion.objects.get(file=self.document, version_number=1)
        downloaded = self.client.get(
            f"/api/files/{self.document.pk}/versions/{old_version.pk}/download/"
        )
        self.assertEqual(self.read_download(downloaded), b"original notes")
        self.assertIn("Moved 0 demo folders", self.flatten())
        self.assertTrue(get_folder_path(self.owner, self.demo).is_dir())

    def test_name_conflict_leaves_everything_in_old_location(self):
        occupied = create_folder(self.owner, "Reports")
        keep = self.upload("keep.txt", b"keep me", folder=occupied)
        with self.assertRaises(CommandError):
            self.flatten()
        for folder in self.folders:
            folder.refresh_from_db()
            self.assertEqual(folder.parent_id, self.demo.pk)
            self.assertTrue(get_folder_path(self.owner, folder).is_dir())
        self.assertEqual(get_file_path(self.owner, keep).read_bytes(), b"keep me")

    def test_failed_directory_move_rolls_back_metadata_and_previous_moves(self):
        rename = Path.rename

        def fail_reports(path, target):
            if path.name == "Reports":
                raise OSError("simulated directory move failure")
            return rename(path, target)

        with (
            patch.object(Path, "rename", fail_reports),
            self.assertRaises(CommandError),
        ):
            self.flatten()
        for folder in self.folders:
            folder.refresh_from_db()
            self.assertEqual(folder.parent_id, self.demo.pk)
            self.assertTrue(get_folder_path(self.owner, folder).is_dir())
        self.document.refresh_from_db()
        self.assertEqual(
            get_file_path(self.owner, self.document).read_bytes(), b"updated notes"
        )

    def test_seeder_does_not_duplicate_legacy_nested_samples(self):
        with (
            patch(
                "files.management.commands.seed_demo.Command.check_local_environment"
            ),
            self.assertRaises(CommandError) as raised,
        ):
            call_command("seed_demo", username=self.owner.username, stdout=StringIO())
        self.assertIn("flatten_demo_folders", str(raised.exception))
        self.assertEqual(Folder.objects.filter(parent_id=None).count(), 1)
        self.assertEqual(File.objects.count(), 1)

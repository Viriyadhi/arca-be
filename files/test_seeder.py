from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from files.management.commands.seed_demo import ROOT_NAME, Command, sample_content
from files.models import File, Folder
from files.services import get_file_path, get_folder_path
from storage.models import RedundantCopy
from storage.test_utils import StorageTestCase
from versions.models import FileVersion


class SeederTests(StorageTestCase):
    def seed(self, username=None):
        output = StringIO()
        # Only bypass the environment guard: all services use isolated DB/storage.
        with patch.object(Command, "check_local_environment"):
            call_command(
                "seed_demo", username=username or self.owner.username, stdout=output
            )
        return output.getvalue()

    def test_dataset_history_protection_and_safe_rerun(self):
        user_count = get_user_model().objects.count()
        self.seed()
        self.assertEqual(get_user_model().objects.count(), user_count)
        self.assertEqual(Folder.objects.filter(owner=self.owner).count(), 7)
        self.assertEqual(
            Folder.objects.filter(owner=self.owner, parent_id=None).count(), 4
        )
        documents = Folder.objects.get(owner=self.owner, name="Documents")
        parent = documents
        for name in ("University", "Semester One", "Assignments"):
            parent = Folder.objects.get(owner=self.owner, name=name, parent=parent)
        self.assertEqual(File.objects.filter(folder=documents).count(), 3)
        self.assertEqual(File.objects.filter(owner=self.owner).count(), 8)
        self.assertFalse(File.objects.filter(owner=self.other).exists())
        for folder in Folder.objects.all():
            self.assertTrue(get_folder_path(self.owner, folder).is_dir())
        files = list(File.objects.filter(owner=self.owner))
        before = {}
        for file in files:
            before[file.pk] = get_file_path(self.owner, file).read_bytes()
        self.assertLess(sum(len(content) for content in before.values()), 1_000_000)
        notes = File.objects.get(name="project-notes.txt")
        self.assertEqual(before[notes.pk], sample_content(notes.name, 3))
        self.assertEqual(FileVersion.objects.filter(file=notes).count(), 3)
        for version in (1, 2):
            response = self.client.get(
                f"/api/files/{notes.pk}/versions/"
                f"{FileVersion.objects.get(file=notes, version_number=version).pk}/download/"
            )
            self.assertEqual(
                self.read_download(response), sample_content(notes.name, version)
            )
        self.assertEqual(
            RedundantCopy.objects.filter(verification_status="verified").count(), 4
        )
        folders_before = list(Folder.objects.order_by("pk").values())
        version_count = FileVersion.objects.count()
        copies = list(RedundantCopy.objects.values())
        self.assertIn("0 files created, 8 existing files skipped", self.seed())
        self.assertEqual(list(Folder.objects.order_by("pk").values()), folders_before)
        self.assertEqual(File.objects.count(), 8)
        self.assertEqual(FileVersion.objects.count(), version_count)
        self.assertEqual(list(RedundantCopy.objects.values()), copies)
        for file in files:
            self.assertEqual(
                get_file_path(self.owner, file).read_bytes(), before[file.pk]
            )

    def test_existing_sample_and_other_user_data_are_preserved(self):
        from files.services import create_folder, delete_file

        create_folder(self.owner, ROOT_NAME)
        documents = create_folder(self.owner, "Documents")
        existing = self.upload("project-notes.txt", b"my real notes", folder=documents)
        other = self.upload("personal.txt", b"other user's data", owner=self.other)
        self.seed()
        self.assertEqual(
            get_file_path(self.owner, existing).read_bytes(), b"my real notes"
        )
        self.assertEqual(FileVersion.objects.filter(file=existing).count(), 1)
        self.assertFalse(RedundantCopy.objects.filter(file=existing).exists())
        self.assertEqual(
            get_file_path(self.other, other).read_bytes(), b"other user's data"
        )
        delete_file(self.owner, existing.pk)
        self.seed()
        existing.refresh_from_db()
        self.assertIsNotNone(existing.deleted_at)
        self.assertEqual(File.objects.filter(owner=self.owner).count(), 8)

    def test_unknown_or_inactive_user_creates_nothing(self):
        with self.assertRaises(CommandError):
            self.seed("does-not-exist")
        self.owner.is_active = False
        self.owner.save(update_fields=["is_active"])
        with self.assertRaises(CommandError):
            self.seed()
        self.assertEqual(Folder.objects.count(), 0)
        self.assertEqual(File.objects.count(), 0)


class SeederEnvironmentTests(SimpleTestCase):
    def test_local_guard_accepts_only_local_database_and_storage(self):
        with TemporaryDirectory(prefix="arca-seed-guard-") as directory:
            base = Path(directory) / "arca-be"
            storage = Path(directory) / "test-storage"
            roots = [storage / name for name in ("primary", "history", "copies")]
            for path in roots:
                path.mkdir(parents=True)
            configuration = SimpleNamespace(
                DEBUG=True,
                BASE_DIR=base,
                DATABASES={
                    "default": {
                        "ENGINE": "django.db.backends.mysql",
                        "NAME": "arca_dev",
                        "HOST": "127.0.0.1",
                    }
                },
                PRIMARY_STORAGE_PATH=roots[0],
                VERSION_STORAGE_PATH=roots[1],
                REDUNDANCY_STORAGE_PATH=roots[2],
            )
            module = "files.management.commands.seed_demo"
            with (
                patch(f"{module}.settings", configuration),
                patch(f"{module}.which", return_value="xdelta3"),
            ):
                Command().check_local_environment()
                configuration.DATABASES["default"]["NAME"] = "arca_staging"
                with self.assertRaises(CommandError):
                    Command().check_local_environment()
                configuration.DATABASES["default"]["NAME"] = "arca_dev"
                configuration.REDUNDANCY_STORAGE_PATH = Path(directory)
                with self.assertRaises(CommandError):
                    Command().check_local_environment()

    @override_settings(DEBUG=False)
    def test_refuses_non_development_environment(self):
        with self.assertRaises(CommandError):
            Command().check_local_environment()

    @override_settings(DEBUG=True)
    def test_refuses_database_other_than_local_mysql(self):
        with self.assertRaises(CommandError):
            Command().check_local_environment()

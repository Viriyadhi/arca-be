"""Small, additive sample data for the local development checkout."""

from pathlib import Path
from shutil import which

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError

from files.models import File, Folder
from files.services import create_folder, get_folder_path, replace_file, upload_file
from storage.services import protect_file

ROOT_NAME = "Arca Demo"
SAMPLES = (
    ("Documents", "project-notes.txt", True),
    ("Documents", "meeting-notes.txt", True),
    ("Documents", "reading-list.txt", False),
    ("Reports", "storage-report.csv", True),
    ("Reports", "weekly-summary.txt", False),
    ("Reports", "checklist.txt", False),
    ("Examples", "sample-log.txt", True),
    ("Examples", "welcome.txt", False),
)


def sample_content(name, version=1):
    if name.endswith(".csv"):
        return b"category,bytes\ndocuments,12000\nreports,6000\n"
    return (
        f"Arca local demonstration: {name}\nVersion {version}\n"
        + "Sample content for browsing and download tests.\n" * 64
    ).encode()


def validate_local_environment():
    database = settings.DATABASES["default"]
    if (
        not settings.DEBUG
        or database.get("NAME") != "arca_dev"
        or database.get("ENGINE") != "django.db.backends.mysql"
        or database.get("HOST") not in {"localhost", "127.0.0.1", "::1"}
    ):
        raise CommandError("Use DEBUG=True with the local arca_dev MySQL database.")

    storage_root = (Path(settings.BASE_DIR).parent / "test-storage").resolve()
    for name in (
        "PRIMARY_STORAGE_PATH",
        "VERSION_STORAGE_PATH",
        "REDUNDANCY_STORAGE_PATH",
    ):
        path = Path(getattr(settings, name)).resolve()
        if not path.is_relative_to(storage_root) or not path.is_dir():
            raise CommandError(
                f"{name} must be an existing directory under {storage_root}."
            )
    if which("xdelta3") is None:
        raise CommandError("Install xdelta3 before creating sample history.")


class Command(BaseCommand):
    help = "Add small demo files to an existing local user; preserve existing data."

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True)

    def check_local_environment(self):
        validate_local_environment()

    def get_or_create_folder(self, owner, name, parent=None):
        folder = Folder.objects.filter(
            owner_id=owner.pk, parent=parent, name=name
        ).first()
        if folder is None:
            return create_folder(owner, name, parent=parent)
        if not get_folder_path(owner, folder).is_dir():
            raise CommandError(f"The existing folder {name!r} is missing on storage.")
        return folder

    def handle(self, *args, **options):
        self.check_local_environment()
        owner = get_user_model().objects.filter(username=options["username"]).first()
        if owner is None or not owner.is_active:
            raise CommandError("Choose an existing, active local username.")

        legacy_root = Folder.objects.filter(
            owner_id=owner.pk, parent_id=None, name=ROOT_NAME
        ).first()
        if (
            legacy_root
            and Folder.objects.filter(
                owner_id=owner.pk,
                parent=legacy_root,
                name__in=("Documents", "Reports", "Examples"),
            ).exists()
        ):
            raise CommandError(
                "The existing demo uses the older nested layout. First run "
                f"flatten_demo_folders --username {owner.get_username()} "
                "to move those folders to your storage root without duplicating data."
            )

        created = skipped = 0
        try:
            self.get_or_create_folder(owner, ROOT_NAME)
            folders = {
                name: self.get_or_create_folder(owner, name)
                for name in ("Documents", "Reports", "Examples")
            }
            parent = folders["Documents"]
            for name in ("University", "Semester One", "Assignments"):
                parent = self.get_or_create_folder(owner, name, parent=parent)
            for folder_name, name, protected in SAMPLES:
                folder = folders[folder_name]
                # Include retained deleted files: reruns must not recreate them.
                if File.objects.filter(
                    owner_id=owner.pk, folder=folder, name=name
                ).exists():
                    self.stdout.write(f"Skipped existing sample: {folder_name}/{name}")
                    skipped += 1
                    continue
                stored_file = upload_file(
                    owner, SimpleUploadedFile(name, sample_content(name)), folder=folder
                )
                if name == "project-notes.txt":
                    for version in (2, 3):
                        stored_file = replace_file(
                            owner,
                            stored_file.pk,
                            SimpleUploadedFile(name, sample_content(name, version)),
                        )
                if protected:
                    protect_file(owner, stored_file.pk)
                created += 1
        except Exception as error:
            raise CommandError(
                "Seeding stopped; completed samples were kept. Existing files are "
                "always skipped, including incomplete samples from a failed run. "
                f"Cause: {error}"
            ) from error

        self.stdout.write(
            f"Arca Demo for {owner.username}: {created} files created, "
            f"{skipped} existing files skipped."
        )
        self.stdout.write("Browse root contents: /api/folders/")
        for name, folder in folders.items():
            self.stdout.write(
                f"/{name} (folder ID {folder.pk}): /api/folders/?folder_id={folder.pk}"
            )

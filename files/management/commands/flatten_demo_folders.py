"""Move the three legacy demo folders to the local user's storage root."""

from contextlib import AbstractContextManager
from typing import cast

from django.contrib.auth import get_user_model
from django.core.exceptions import ObjectDoesNotExist
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, transaction

from files.models import Folder
from files.services import get_folder_path

from .seed_demo import ROOT_NAME, validate_local_environment


class Command(BaseCommand):
    help = "Move legacy demo folders to root, preserving IDs, contents and history."

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True)

    def handle(self, *args, **options):
        validate_local_environment()
        owner = get_user_model().objects.filter(username=options["username"]).first()
        if owner is None or not owner.is_active:
            raise CommandError("Choose an existing, active local username.")

        moved = []
        demo = None
        try:
            with cast(AbstractContextManager[None], transaction.atomic(durable=True)):
                get_user_model().objects.select_for_update().get(pk=owner.pk)
                demo = Folder.objects.filter(
                    owner_id=owner.pk, parent_id=None, name=ROOT_NAME
                ).first()
                if demo is None:
                    raise CommandError("There is no Arca Demo folder for this user.")
                folders = list(
                    Folder.objects.select_for_update()
                    .filter(
                        owner_id=owner.pk,
                        parent=demo,
                        name__in=("Documents", "Reports", "Examples"),
                    )
                    .order_by("pk")
                )
                plan = []
                # Check every destination before changing metadata or directories.
                for folder in folders:
                    source = get_folder_path(owner, folder)
                    if not source.is_dir():
                        raise CommandError(
                            f"The source directory for {folder.name} is missing."
                        )
                    folder.parent = None
                    folder.full_clean()
                    destination = get_folder_path(owner, folder)
                    if destination.exists() or destination.is_symlink():
                        raise CommandError(
                            f"/{folder.name} already exists; nothing was overwritten."
                        )
                    plan.append((folder, source, destination))
                for folder, source, destination in plan:
                    source.rename(destination)
                    moved.append((folder.pk, source, destination))
                    folder.save(update_fields=["parent"])
        except Exception as error:
            # A DB transaction cannot roll back directory moves. Confirm the DB
            # parent before undoing each move, including uncertain commit errors.
            for folder_id, source, destination in reversed(moved):
                try:
                    folder = Folder.objects.get(pk=folder_id, owner_id=owner.pk)
                    if demo is not None and folder.parent_id == demo.pk:
                        destination.rename(source)
                except (DatabaseError, OSError, ObjectDoesNotExist) as cleanup_error:
                    raise CommandError(
                        "The move stopped and its storage state needs review. "
                        "No contents were deleted. Do not move or reseed these folders "
                        f"until checked. Cause: {cleanup_error}"
                    ) from error
            raise CommandError(
                f"No existing contents were overwritten. Cause: {error}"
            ) from error

        self.stdout.write(
            f"Moved {len(moved)} demo folders to / for {owner.get_username()}."
        )
        for folder_id, _, destination in moved:
            self.stdout.write(f"/{destination.name}: unchanged folder ID {folder_id}")
        self.stdout.write("Browse root contents: /api/folders/")

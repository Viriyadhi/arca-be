from datetime import datetime
from typing import TYPE_CHECKING, ClassVar, cast

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import models
from django.db.models.functions import Coalesce


class Folder(models.Model):
    owner_id: int | None
    parent_id: int | None
    deleted_with_id: int | None
    objects = models.Manager()

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="folders",
    )

    if TYPE_CHECKING:
        # Type-checker placeholders. Django installs the fields below at runtime.
        name: str = ""
        parent: "Folder | None" = None
        created_at: datetime | None = None
        deleted_at: datetime | None = None
        deleted_with: "Folder | None" = None
    else:
        name = models.CharField(max_length=255, db_collation="utf8mb4_0900_bin")
        parent = models.ForeignKey(
            "self",
            on_delete=models.PROTECT,
            null=True,
            blank=True,
            related_name="children",
        )
        created_at = models.DateTimeField(auto_now_add=True)
        deleted_at = models.DateTimeField(null=True, blank=True)
        deleted_with = models.ForeignKey(
            "self",
            on_delete=models.PROTECT,
            null=True,
            blank=True,
            related_name="deleted_folders",
        )

    class Meta:
        constraints: ClassVar[list[models.UniqueConstraint]] = [
            models.UniqueConstraint(
                "owner",
                Coalesce(
                    "parent",
                    models.Value(0),
                    output_field=models.BigIntegerField(),
                ),
                "name",
                models.Case(
                    models.When(deleted_at__isnull=True, then=models.Value(1)),
                    default=models.Value(None),
                    output_field=models.IntegerField(),
                ),
                name="files_folder_name_per_parent",
            ),
        ]

    def clean(self):
        super().clean()
        name = self.name or ""

        if (
            not name.strip()
            or name in {".", ".."}
            or any(char in name for char in ("/", "\\", "\x00"))
        ):
            raise ValidationError({"name": "Enter a folder name, not a path"})

        if self.owner_id is not None and self.parent_id is not None:
            try:
                parent = cast("Folder", self.parent)
            except ObjectDoesNotExist:
                raise ValidationError({"parent": "Parent folder does not exist."})

            if parent.owner_id != self.owner_id:
                raise ValidationError(
                    {"parent": "Parent folder must belong to the same user."}
                )

            if self.deleted_at is None and parent.deleted_at is not None:
                raise ValidationError({"parent": "Choose an active parent folder."})

            if self.pk is not None and self.parent_id == self.pk:
                raise ValidationError({"parent": "A folder cannot be its own parent."})

            ancestor: Folder | None = parent
            visited: set[int] = set()

            while ancestor is not None:
                if self.deleted_at is None and ancestor.deleted_at is not None:
                    raise ValidationError({"parent": "Choose an active parent folder."})
                if ancestor.pk == self.pk or ancestor.pk in visited:
                    raise ValidationError(
                        {"parent": "Parent folder hierarchy must not contain a loop."}
                    )

                visited.add(ancestor.pk)
                try:
                    ancestor = ancestor.parent
                except ObjectDoesNotExist:
                    raise ValidationError(
                        {"parent": "Parent folder hierarchy is invalid."}
                    )
        if self.owner_id is not None and self.deleted_at is None:
            duplicates = Folder.objects.filter(
                owner_id=self.owner_id,
                parent_id=self.parent_id,
                name=name,
                deleted_at__isnull=True,
            ).exclude(pk=self.pk)

            if duplicates.exists():
                raise ValidationError(
                    {"name": "A folder with this name already exists here."}
                )

            if File.objects.filter(
                owner_id=self.owner_id,
                folder_id=self.parent_id,
                name=name,
                deleted_at__isnull=True,
            ).exists():
                raise ValidationError({"name": "A file already uses this name here."})


class File(models.Model):
    owner_id: int | None
    folder_id: int | None
    deleted_with_id: int | None

    objects = models.Manager()

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="files",
    )

    if TYPE_CHECKING:
        folder: Folder | None = None
        name: str = ""
    else:
        folder = models.ForeignKey(
            Folder,
            on_delete=models.PROTECT,
            null=True,
            blank=True,
            related_name="files",
        )
        name = models.CharField(max_length=255, db_collation="utf8mb4_0900_bin")

    size_bytes = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    deleted_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    has_been_restored = models.BooleanField(
        default=False,  # pyright: ignore[reportArgumentType]
    )
    if TYPE_CHECKING:
        deleted_with: Folder | None = None
    else:
        deleted_with = models.ForeignKey(
            Folder,
            on_delete=models.PROTECT,
            null=True,
            blank=True,
            related_name="deleted_files",
        )

    class Meta:
        constraints: ClassVar[list[models.UniqueConstraint]] = [
            models.UniqueConstraint(
                "owner",
                Coalesce(
                    "folder",
                    models.Value(0),
                    output_field=models.BigIntegerField(),
                ),
                "name",
                models.Case(
                    models.When(
                        deleted_at__isnull=True,
                        then=models.Value(1),
                    ),
                    default=models.Value(None),
                    output_field=models.IntegerField(),
                ),
                name="files_file_name_per_folder",
            ),
        ]

    def clean(self) -> None:
        super().clean()

        file_name = self.name or ""

        if (
            not file_name.strip()
            or file_name in {".", ".."}
            or any(char in file_name for char in ("/", "\\", "\x00"))
        ):
            raise ValidationError({"name": "Enter a file name without folder paths."})

        if self.owner_id is None:
            return

        if self.folder_id is not None:
            try:
                containing_folder = cast(Folder, self.folder)
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"folder": "Folder not found in your storage."}
                ) from None

            if containing_folder.owner_id != self.owner_id:
                raise ValidationError({"folder": "Folder not found in your storage."})

            if self.deleted_at is None and containing_folder.deleted_at is not None:
                raise ValidationError({"folder": "Choose an active folder."})

        if self.deleted_at is not None:
            return

        name_taken = (
            File.objects.filter(
                owner_id=self.owner_id,
                folder_id=self.folder_id,
                name=file_name,
                deleted_at__isnull=True,
            )
            .exclude(pk=self.pk)
            .exists()
        )

        if name_taken:
            raise ValidationError(
                {"name": "A file with this name already exists here."}
            )

        folder_name_taken = Folder.objects.filter(
            owner_id=self.owner_id,
            parent_id=self.folder_id,
            name=file_name,
            deleted_at__isnull=True,
        ).exists()

        if folder_name_taken:
            raise ValidationError({"name": "A folder already uses this name here."})

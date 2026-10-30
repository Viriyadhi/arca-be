from typing import TYPE_CHECKING, ClassVar, cast

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone


class FileVersion(models.Model):
    if TYPE_CHECKING:
        file_id: int | None
        previous_version_id: int | None

    objects = models.Manager()

    file = models.ForeignKey(
        "files.File",
        on_delete=models.PROTECT,
        related_name="versions",
    )
    version_number = models.PositiveIntegerField()
    previous_version = models.OneToOneField(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="next_version",
    )

    size_bytes = models.PositiveBigIntegerField()
    sha256 = models.CharField(
        max_length=64,
        validators=[
            RegexValidator(
                regex=r"\A[0-9a-f]{64}\Z",
                message="Enter a valid SHA-256 checksum.",
            ),
        ],
    )
    created_at = models.DateTimeField(default=timezone.now)

    delta_path = models.CharField(max_length=1024, blank=True)
    delta_size = models.PositiveBigIntegerField(null=True, blank=True)
    compressed_delta_size = models.PositiveBigIntegerField(
        null=True,
        blank=True,
    )
    compression_algorithm = models.CharField(
        max_length=16,
        choices=[("zstd", "Zstandard")],
        blank=True,
    )

    class Meta:
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(
                fields=["file", "version_number"],
                name="versions_file_number_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(version_number__gte=1),
                name="versions_number_at_least_one",
            ),
        ]

    def clean(self) -> None:
        super().clean()

        delta_details = (
            bool(self.delta_path),
            self.delta_size is not None,
            self.compressed_delta_size is not None,
            bool(self.compression_algorithm),
        )
        if any(delta_details) and not all(delta_details):
            raise ValidationError(
                "Provide the delta path, both sizes, and compression algorithm together."
            )

        version_number = cast(int, self.version_number)
        if not isinstance(version_number, int) or version_number < 1:
            return

        if self.previous_version_id is None:
            if version_number != 1:
                raise ValidationError(
                    {"previous_version": "Choose the immediately preceding version."}
                )
            return

        if version_number == 1:
            raise ValidationError(
                {"previous_version": "The first version has no previous version."}
            )

        if self.pk is not None and self.previous_version_id == self.pk:
            raise ValidationError(
                {"previous_version": "A version cannot be its own previous version."}
            )

        try:
            previous_version = cast("FileVersion", self.previous_version)
        except ObjectDoesNotExist:
            raise ValidationError(
                {"previous_version": "The previous version could not be found."}
            ) from None

        if self.file_id is None:
            return

        if previous_version.file_id != self.file_id:
            raise ValidationError(
                {"previous_version": "Choose a previous version of this same file."}
            )

        previous_number = cast(int, previous_version.version_number)
        if version_number != previous_number + 1:
            raise ValidationError(
                {"version_number": "Version numbers must increase by one."}
            )

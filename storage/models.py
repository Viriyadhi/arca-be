from typing import TYPE_CHECKING, cast

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import models

if TYPE_CHECKING:
    from versions.models import FileVersion


class RedundantCopy(models.Model):
    if TYPE_CHECKING:
        file_id: int | None
        version_id: int | None

    objects = models.Manager()

    file = models.OneToOneField(
        "files.File",
        on_delete=models.PROTECT,
        related_name="redundant_copy",
    )
    version = models.ForeignKey(
        "versions.FileVersion",
        on_delete=models.PROTECT,
        related_name="redundant_copies",
    )
    relative_path = models.CharField(max_length=1024, blank=True)
    stored_size = models.PositiveBigIntegerField(null=True, blank=True)
    compression_algorithm = models.CharField(
        max_length=16,
        choices=[("zstd", "Zstandard")],
        null=True,
        blank=True,
    )
    verification_status = models.CharField(
        max_length=16,
        choices=[
            ("pending", "Pending verification"),
            ("verified", "Verified"),
            ("failed", "Verification failed"),
        ],
        default="pending",
    )
    verified_at = models.DateTimeField(null=True, blank=True)

    def clean(self) -> None:
        super().clean()

        if self.file_id is not None and self.version_id is not None:
            try:
                version = cast("FileVersion", self.version)
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"version": "The file version could not be found."}
                ) from None

            if version.file_id != self.file_id:
                raise ValidationError(
                    {"version": "Choose a version belonging to this same file."}
                )

        if self.verification_status == "verified" and (
            not self.relative_path
            or self.stored_size is None
            or self.verified_at is None
        ):
            raise ValidationError(
                "A verified copy needs a location, stored size and verification time."
            )

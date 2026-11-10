from django.conf import settings
from django.db import models

class Quota(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="quota",
    )
    quota_bytes = models.BigIntegerField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quota_bytes__gt=0),
                name="quota_bytes_gt_zero",
            )
        ]

    def __str__(self):
        return f"{self.user.username} - {self.quota_bytes} bytes"
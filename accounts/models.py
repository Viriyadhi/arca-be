from django.contrib.auth.models import AbstractUser
from django.db import models

# Create your models here.\


class User(AbstractUser):
    pass


class LoginAttemptWindow(models.Model):
    key = models.CharField(max_length=64, primary_key=True, editable=False)
    failed_attempts = models.PositiveSmallIntegerField(default=0)  # pyright: ignore[reportArgumentType]
    expires_at = models.DateTimeField(db_index=True)
    objects = models.Manager()

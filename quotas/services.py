from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Sum

from versions.models import FileVersion

from .models import Quota

QUOTA_USER_COUNT = 4


def calculate_quota_bytes(total_budget_bytes, max_users=QUOTA_USER_COUNT):
    if isinstance(total_budget_bytes, bool) or not isinstance(total_budget_bytes, int):
        raise TypeError("Storage budget must be an integer number of bytes.")

    if total_budget_bytes <= 0:
        raise ValueError("Storage budget must be positive.")

    if isinstance(max_users, bool) or not isinstance(max_users, int):
        raise TypeError("Maximum users must be an integer.")

    if max_users <= 0:
        raise ValueError("Maximum users must be positive.")

    quota_bytes = total_budget_bytes // max_users
    if quota_bytes <= 0:
        raise ValueError("Storage budget must provide at least one byte per user.")

    return quota_bytes


def create_user_quota(
    user,
    total_budget_bytes=None,
    max_users=QUOTA_USER_COUNT,
):
    User = get_user_model()

    if not isinstance(user, User):
        raise TypeError("Expected a valid User instance.")

    if user.pk is None or user._state.adding:
        raise ValueError("User must be saved before assigning a quota.")

    if total_budget_bytes is None:
        total_budget_bytes = settings.ALLOCATABLE_STORAGE_BYTES

    quota_bytes = calculate_quota_bytes(
        total_budget_bytes,
        max_users
    )

    quota, created = Quota.objects.get_or_create(
        user=user,
        defaults={
            "quota_bytes": quota_bytes
        }
    )

    return quota, created


def get_user_quota(user):
    User = get_user_model()

    if not isinstance(user, User):
        raise TypeError("Expected a valid User instance.")

    if user.pk is None or user._state.adding:
        raise ValueError("User must be saved before retrieving a quota.")

    try:
        return Quota.objects.get(user=user)
    except Quota.DoesNotExist:
        raise ValidationError(
            "Your storage quota has not been configured. Contact the administrator.",
            code="quota_not_configured",
        ) from None


def update_user_quota(user, new_quota_bytes):
    User = get_user_model()

    if not isinstance(user, User):
        raise TypeError("Expected a valid User instance.")

    if user.pk is None or user._state.adding:
        raise ValueError("User must be saved before updating a quota.")

    if isinstance(new_quota_bytes, bool) or not isinstance(new_quota_bytes, int):
        raise TypeError("Quota limit must be an integer.")

    if new_quota_bytes <= 0:
        raise ValueError("Quota limit must be positive.")

    quota = Quota.objects.get(user=user)

    quota.quota_bytes = new_quota_bytes
    quota.save(update_fields=["quota_bytes"])

    return quota


def delete_user_quota(user):
    User = get_user_model()

    if not isinstance(user, User):
        raise TypeError("Expected a valid User instance.")

    if user.pk is None or user._state.adding:
        raise ValueError("User must be saved before deleting a quota.")

    quota = Quota.objects.get(user=user)
    quota.delete()

    return True


def get_user_quota_usage(user):
    User = get_user_model()

    if not isinstance(user, User):
        raise TypeError("Expected a valid User instance.")

    if user.pk is None or user._state.adding:
        raise ValueError("User must be saved before retrieving quota usage.")

    result = FileVersion.objects.filter(
        file__owner_id=user.pk,
    ).aggregate(total=Sum("size_bytes"))

    return result["total"] or 0


def ensure_user_quota_available(user, additional_bytes):
    User = get_user_model()

    if not isinstance(user, User):
        raise TypeError("Expected a valid User instance.")

    if user.pk is None or user._state.adding:
        raise ValueError("User must be saved before checking quota.")

    if isinstance(additional_bytes, bool) or not isinstance(additional_bytes, int):
        raise TypeError("Additional quota usage must be an integer.")

    if additional_bytes < 0:
        raise ValueError("Additional quota usage cannot be negative.")

    quota = get_user_quota(user)
    projected_usage = get_user_quota_usage(user) + additional_bytes

    if projected_usage > quota.quota_bytes:
        raise ValidationError("User quota exceeded.", code="quota_exceeded")

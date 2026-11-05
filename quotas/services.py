
# from django.db import transaction

from quotas.models import Quota
from django.contrib.auth import get_user_model

def calculate_quota_bytes(total_budget_bytes, max_users=4):
    if total_budget_bytes <= 0:
        raise ValueError("Storage budget must be positive.")

    if max_users <= 0:
        raise ValueError("Maximum users must be positive.")

    return total_budget_bytes // max_users

def create_user_quota(user, total_budget_bytes, max_users=4):
    User = get_user_model()

    if not isinstance(user, User):
        raise TypeError("Expected a valid User instance.")

    if user.pk is None or user._state.adding:
        raise ValueError("User must be saved before assigning a quota.")
        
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

    return Quota.objects.get(user=user)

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
from contextlib import AbstractContextManager
from datetime import timedelta
from math import ceil
from typing import cast

from django.contrib.auth import authenticate, get_user_model
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import LoginAttemptWindow

MAX_FAILURES = 5
WINDOW = timedelta(minutes=5)


def authenticate_with_limit(request, username, password):
    user_model = get_user_model()
    try:
        account = user_model._default_manager.get_by_natural_key(username)
        identity = f"user:{account.pk}"
    except user_model.DoesNotExist:
        identity = f"username:{user_model.normalize_username(username).casefold()}"

    ip = request.META.get("REMOTE_ADDR", "unknown")
    key = salted_hmac(
        "arca.login-attempt",
        f"{identity}\0{ip}",
        algorithm="sha256",
    ).hexdigest()

    # Finish any competing inserts before taking the row lock for authentication.
    LoginAttemptWindow.objects.get_or_create(
        pk=key,
        defaults={"expires_at": timezone.now()},
    )
    with cast(AbstractContextManager[None], transaction.atomic()):
        window = LoginAttemptWindow.objects.select_for_update().get(pk=key)
        now = timezone.now()

        if window.expires_at <= now:
            window.failed_attempts = 0
            window.expires_at = now + WINDOW

        if window.failed_attempts >= MAX_FAILURES:
            retry_after = ceil((window.expires_at - now).total_seconds())
            return None, retry_after

        user = authenticate(request, username=username, password=password)
        if user is not None:
            window.failed_attempts = 0
            window.expires_at = now
            window.save(update_fields=["failed_attempts", "expires_at"])
            return user, None

        window.failed_attempts += 1
        window.save(update_fields=["failed_attempts", "expires_at"])
        return None, None

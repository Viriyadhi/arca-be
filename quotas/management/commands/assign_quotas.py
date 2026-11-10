from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from quotas.services import (
    QUOTA_USER_COUNT,
    calculate_quota_bytes,
    create_user_quota,
)


class Command(BaseCommand):
    help = "Assign missing equal quotas to the four existing Arca users."

    def handle(self, *args, **options):
        total_budget_bytes = settings.ALLOCATABLE_STORAGE_BYTES

        try:
            quota_bytes = calculate_quota_bytes(total_budget_bytes)
        except (TypeError, ValueError) as error:
            raise CommandError(f"Invalid ALLOCATABLE_STORAGE_BYTES: {error}") from None

        User = get_user_model()
        users = list(User._default_manager.order_by("pk"))

        if not users:
            raise CommandError("No application users were found. No quotas assigned.")

        if len(users) > QUOTA_USER_COUNT:
            raise CommandError(
                f"Expected no more than {QUOTA_USER_COUNT} application users; "
                f"found {len(users)}. No quotas were assigned."
            )

        created_count = 0
        with transaction.atomic():
            for user in users:
                _, created = create_user_quota(user)
                created_count += int(created)

        existing_count = len(users) - created_count
        self.stdout.write(
            self.style.SUCCESS(
                f"Quota assignment complete for {len(users)} of "
                f"{QUOTA_USER_COUNT} users: created {created_count}, "
                f"kept {existing_count} existing; new quotas use "
                f"{quota_bytes} bytes per user."
            )
        )

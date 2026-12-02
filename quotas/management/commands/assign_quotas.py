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

    def add_arguments(self, parser):
        parser.add_argument(
            "--check",
            nargs=QUOTA_USER_COUNT,
            metavar="USERNAME",
            help="Verify the four specified users' quota allocations without changing them.",
        )

    def handle(self, *args, **options):
        total_budget_bytes = settings.ALLOCATABLE_STORAGE_BYTES

        try:
            quota_bytes = calculate_quota_bytes(total_budget_bytes)
        except (TypeError, ValueError) as error:
            raise CommandError(f"Invalid ALLOCATABLE_STORAGE_BYTES: {error}") from None

        if options["check"] is not None:
            self.check_allocations(options["check"], quota_bytes)
            return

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

    def check_allocations(self, usernames, quota_bytes):
        if len(usernames) != QUOTA_USER_COUNT or len(set(usernames)) != QUOTA_USER_COUNT:
            raise CommandError(f"Specify {QUOTA_USER_COUNT} distinct application usernames.")

        User = get_user_model()
        users = {
            user["username"]: user
            for user in User._default_manager.values(
                "username", "is_active", "quota__quota_bytes"
            )
        }

        problems = []
        for username in usernames:
            user = users.get(username)
            if user is None:
                problems.append(f"{username}: account not found.")
                continue
            if not user["is_active"]:
                problems.append(f"{username}: account is inactive.")

            limit = user["quota__quota_bytes"]
            if limit is None:
                problems.append(f"{username}: quota not assigned.")
            elif limit != quota_bytes:
                problems.append(f"{username}: expected {quota_bytes} bytes, found {limit} bytes.")

        for username, user in users.items():
            if username not in usernames and user["quota__quota_bytes"] is not None:
                problems.append(f"{username}: quota assigned outside the specified users.")

        if problems:
            raise CommandError("Quota allocation check failed:\n" + "\n".join(problems))

        self.stdout.write(
            self.style.SUCCESS(
                f"Verified {QUOTA_USER_COUNT} users with {quota_bytes} bytes each: "
                + ", ".join(usernames)
                + ". No quotas changed."
            )
        )

from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError
from django.test import TestCase, override_settings
from django.utils import timezone

from files.models import File
from quotas.models import Quota
from quotas.services import (
    calculate_quota_bytes,
    create_user_quota,
    delete_user_quota,
    get_user_quota,
    get_user_quota_usage,
    update_user_quota,
)
from versions.models import FileVersion

User = get_user_model()


class QuotaServiceTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            username="quota_test_user",
            password="test-password-123"
        )

    def test_calculate_quota_bytes(self):
        result = calculate_quota_bytes(1024**4, 4)

        self.assertEqual(result, 256 * 1024**3)

    def test_create_user_quota(self):
        quota, created = create_user_quota(
            self.user,
            1024**4,
            4
        )

        self.assertTrue(created)
        self.assertEqual(quota.quota_bytes, 256 * 1024**3)

    def test_get_user_quota(self):
        create_user_quota(self.user, 1024**4, 4)

        quota = get_user_quota(self.user)

        self.assertEqual(quota.user, self.user)

    def test_get_user_quota_usage_counts_retained_versions_and_deleted_files(self):
        active_file = File.objects.create(
            owner=self.user,
            name="active.txt",
            size_bytes=23,
            sha256="a" * 64,
        )
        first_version = FileVersion.objects.create(
            file=active_file,
            version_number=1,
            size_bytes=20,
            sha256="b" * 64,
        )
        FileVersion.objects.create(
            file=active_file,
            version_number=2,
            previous_version=first_version,
            size_bytes=23,
            sha256="c" * 64,
        )

        deleted_file = File.objects.create(
            owner=self.user,
            name="deleted.txt",
            size_bytes=10,
            sha256="d" * 64,
            deleted_at=timezone.now(),
        )
        FileVersion.objects.create(
            file=deleted_file,
            version_number=1,
            size_bytes=10,
            sha256="e" * 64,
        )

        self.assertEqual(get_user_quota_usage(self.user), 53)

    def test_update_user_quota(self):
        create_user_quota(self.user, 1024**4, 4)

        quota = update_user_quota(
            self.user,
            128 * 1024**3
        )

        self.assertEqual(quota.quota_bytes, 128 * 1024**3)

    def test_delete_user_quota(self):
        create_user_quota(self.user, 1024**4, 4)

        result = delete_user_quota(self.user)

        self.assertTrue(result)
        self.assertFalse(
            Quota.objects.filter(user=self.user).exists()
        )
        self.assertTrue(
            User.objects.filter(pk=self.user.pk).exists()
        )

    def test_reject_invalid_total_budget(self):
        with self.assertRaises(ValueError):
            calculate_quota_bytes(0, 4)

    def test_reject_invalid_max_users(self):
        with self.assertRaises(ValueError):
            calculate_quota_bytes(1024**4, 0)

    def test_reject_invalid_user_type(self):
        with self.assertRaises(TypeError):
            create_user_quota("not-a-user", 1024**4, 4)

    def test_reject_unsaved_user(self):
        unsaved_user = User(username="unsaved_user")

        with self.assertRaises(ValueError):
            create_user_quota(unsaved_user, 1024**4, 4)

    def test_reject_negative_quota_update(self):
        create_user_quota(self.user, 1024**4, 4)

        with self.assertRaises(ValueError):
            update_user_quota(self.user, -100)

    def test_create_existing_quota_does_not_overwrite(self):
        original, created = create_user_quota(
            self.user,
            1024**4,
            4
        )

        self.assertTrue(created)

        updated, created = create_user_quota(
            self.user,
            512**3,
            4
        )

        self.assertFalse(created)
        self.assertEqual(
            updated.quota_bytes,
            original.quota_bytes
        )

    def test_my_quota_endpoint_returns_limit_usage_and_remaining(self):
        create_user_quota(self.user, total_budget_bytes=400, max_users=4)
        stored_file = File.objects.create(
            owner=self.user,
            name="api-test.txt",
            size_bytes=30,
            sha256="a" * 64,
        )
        FileVersion.objects.create(
            file=stored_file,
            version_number=1,
            size_bytes=30,
            sha256="a" * 64,
        )

        self.client.force_login(self.user)
        response = self.client.get("/api/me/quota/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"limit_bytes": 100, "used_bytes": 30, "remaining_bytes": 70},
        )

    def test_my_quota_endpoint_requires_authentication(self):
        response = self.client.get("/api/me/quota/")

        self.assertEqual(response.status_code, 403)

    @override_settings(ALLOCATABLE_STORAGE_BYTES=1_500_000_000_000)
    def test_create_user_quota_uses_configured_budget(self):
        quota, created = create_user_quota(self.user)

        self.assertTrue(created)
        self.assertEqual(quota.quota_bytes, 375_000_000_000)

    def test_my_quota_endpoint_reports_missing_configuration(self):
        self.client.force_login(self.user)
        response = self.client.get("/api/me/quota/")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "quota_not_configured")
        self.assertFalse(Quota.objects.filter(user=self.user).exists())

    def test_my_quota_endpoint_does_not_count_another_owners_files(self):
        create_user_quota(self.user, total_budget_bytes=400)
        other = User.objects.create_user(username="another-owner")
        stored = File.objects.create(owner=other, name="private.txt", size_bytes=200, sha256="a" * 64)
        FileVersion.objects.create(file=stored, version_number=1, size_bytes=200, sha256="a" * 64)
        self.client.force_login(self.user)
        self.assertEqual(
            self.client.get("/api/me/quota/").json(),
            {"limit_bytes": 100, "used_bytes": 0, "remaining_bytes": 100},
        )

    def test_my_quota_endpoint_reports_database_failure(self):
        create_user_quota(self.user, total_budget_bytes=400)
        self.client.force_login(self.user)
        for service in ("get_user_quota", "get_user_quota_usage"):
            with (
                self.subTest(service=service),
                patch(f"quotas.views.{service}", side_effect=OperationalError("test failure")),
                self.assertLogs("quotas.views", level="ERROR"),
            ):
                response = self.client.get("/api/me/quota/")
                self.assertEqual(response.status_code, 503)
                self.assertEqual(
                    response.json(), {"detail": "Your storage quota is temporarily unavailable."}
                )

    def test_calculate_quota_rejects_noninteger_inputs(self):
        for invalid in (True, 4.5, "4", None):
            with self.subTest(value=invalid):
                with self.assertRaises(TypeError):
                    calculate_quota_bytes(invalid, 4)
                with self.assertRaises(TypeError):
                    calculate_quota_bytes(400, invalid)

    def test_calculate_quota_requires_at_least_one_byte_per_user(self):
        for budget in (1, 2, 3):
            with self.subTest(budget=budget), self.assertRaises(ValueError):
                calculate_quota_bytes(budget, 4)
        self.assertEqual(calculate_quota_bytes(4, 4), 1)
        self.assertEqual(calculate_quota_bytes(403, 4), 100)

    def test_assign_quotas_rejects_tiny_budget_without_mutation(self):
        existing = Quota.objects.create(user=self.user, quota_bytes=100)
        User.objects.create_user(username="unconfigured")
        for budget in (1, 2, 3):
            with self.subTest(budget=budget), override_settings(ALLOCATABLE_STORAGE_BYTES=budget):
                with self.assertRaisesMessage(CommandError, "Invalid ALLOCATABLE_STORAGE_BYTES"):
                    call_command("assign_quotas", stdout=StringIO())
                existing.refresh_from_db()
                self.assertEqual(existing.quota_bytes, 100)
                self.assertEqual(Quota.objects.count(), 1)

    @override_settings(ALLOCATABLE_STORAGE_BYTES=400)
    def test_assign_quotas_is_idempotent_and_preserves_existing_limit(self):
        existing = Quota.objects.create(user=self.user, quota_bytes=80)
        other = User.objects.create_user(username="unconfigured")
        for _ in range(2):
            call_command("assign_quotas", stdout=StringIO())
            existing.refresh_from_db()
            self.assertEqual(existing.quota_bytes, 80)
            self.assertEqual(Quota.objects.get(user=other).quota_bytes, 100)
            self.assertEqual(Quota.objects.count(), 2)

    @override_settings(ALLOCATABLE_STORAGE_BYTES=403)
    def test_check_allocations_verifies_four_explicit_users_without_mutation(self):
        users = [self.user] + [
            User.objects.create_user(username=f"quota-user-{index}") for index in range(3)
        ]
        for user in users:
            Quota.objects.create(user=user, quota_bytes=100)
        User.objects.create_user(username="operator-without-quota", is_staff=True)
        before = list(Quota.objects.order_by("pk").values())
        output = StringIO()

        call_command("assign_quotas", "--check", *(user.username for user in users), stdout=output)

        self.assertIn("Verified 4 users with 100 bytes each", output.getvalue())
        self.assertEqual(list(Quota.objects.order_by("pk").values()), before)

    @override_settings(ALLOCATABLE_STORAGE_BYTES=400)
    def test_check_allocations_reports_errors_without_mutation(self):
        inactive = User.objects.create_user(username="inactive", is_active=False)
        User.objects.create_user(username="unconfigured")
        unequal = User.objects.create_user(username="unequal")
        Quota.objects.create(user=inactive, quota_bytes=100)
        Quota.objects.create(user=unequal, quota_bytes=200)
        Quota.objects.create(user=self.user, quota_bytes=100)
        before = list(Quota.objects.order_by("pk").values())

        with self.assertRaises(CommandError) as caught:
            call_command(
                "assign_quotas", "--check", "inactive", "unconfigured", "unequal", "missing"
            )

        message = str(caught.exception)
        for detail in (
            "inactive: account is inactive.",
            "unconfigured: quota not assigned.",
            "unequal: expected 100 bytes, found 200 bytes.",
            "missing: account not found.",
            f"{self.user.username}: quota assigned outside the specified users.",
        ):
            self.assertIn(detail, message)
        self.assertEqual(list(Quota.objects.order_by("pk").values()), before)

    @override_settings(ALLOCATABLE_STORAGE_BYTES=400)
    def test_check_allocations_rejects_duplicate_usernames(self):
        with self.assertRaisesMessage(CommandError, "Specify 4 distinct application usernames."):
            call_command("assign_quotas", "--check", *([self.user.username] * 4))
        self.assertFalse(Quota.objects.exists())

    @override_settings(ALLOCATABLE_STORAGE_BYTES=0)
    def test_check_allocations_rejects_unconfigured_budget(self):
        with self.assertRaisesMessage(CommandError, "Invalid ALLOCATABLE_STORAGE_BYTES"):
            call_command("assign_quotas", "--check", "one", "two", "three", "four")
        self.assertFalse(Quota.objects.exists())

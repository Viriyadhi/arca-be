from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from files.models import File
from versions.models import FileVersion

from quotas.models import Quota
from quotas.services import (
    calculate_quota_bytes,
    create_user_quota,
    get_user_quota,
    get_user_quota_usage,
    update_user_quota,
    delete_user_quota,
)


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
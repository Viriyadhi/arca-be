"""Temporary storage fixtures shared by Files, versions and storage tests."""

# unittest initializes fixtures in setUp, rather than __init__.
# pyright: reportUninitializedInstanceVariable=false

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TransactionTestCase, override_settings
from django.utils.crypto import get_random_string


class StorageTestCase(TransactionTestCase):
    # Django's dynamic test client needs django-stubs to infer response types.
    client: Any

    def setUp(self):
        super().setUp()
        temporary = TemporaryDirectory(prefix="arca-tests-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.primary = self.root / "primary"
        self.secondary = self.root / "secondary"
        self.history = self.secondary / "versions"
        self.copies = self.secondary / "redundancy"
        self.incoming = self.root / "incoming"
        for directory in (self.primary, self.history, self.copies, self.incoming):
            directory.mkdir(parents=True, exist_ok=True)
        overrides = override_settings(
            PRIMARY_STORAGE_PATH=self.primary,
            VERSION_STORAGE_PATH=self.history,
            REDUNDANCY_STORAGE_PATH=self.copies,
            FILE_UPLOAD_TEMP_DIR=str(self.incoming),
        )
        overrides.enable()
        self.addCleanup(overrides.disable)
        self.owner = get_user_model().objects.create_user(username="owner")
        self.other = get_user_model().objects.create_user(username="other")
        from quotas.models import Quota

        for user in (self.owner, self.other):
            Quota.objects.create(user=user, quota_bytes=1_000_000)
        token = get_random_string(32)
        self.client = Client(enforce_csrf_checks=True, HTTP_X_CSRFTOKEN=token)
        self.client.cookies["csrftoken"] = token
        self.client.force_login(self.owner)

    def upload(
        self,
        name="example.txt",
        content=b"example\n" * 1000,
        *,
        owner=None,
        folder=None,
    ):
        from files.services import upload_file

        return upload_file(
            owner or self.owner, SimpleUploadedFile(name, content), folder=folder
        )

    def read_download(self, response):
        self.assertEqual(response.status_code, 200)
        try:
            return b"".join(response.streaming_content)
        finally:
            response.close()

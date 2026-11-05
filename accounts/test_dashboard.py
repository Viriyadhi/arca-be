# unittest initializes fixtures in setUp, rather than __init__.
# pyright: reportUninitializedInstanceVariable=false

import os
import runpy
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, SimpleTestCase, TestCase, override_settings


class DashboardApiTests(TestCase):
    client: Any

    def setUp(self):
        temporary = TemporaryDirectory(prefix="arca-dashboard-tests-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.primary, self.secondary = self.root / "primary", self.root / "secondary"
        self.primary.mkdir()
        self.secondary.mkdir()
        overrides = override_settings(
            PRIMARY_STORAGE_PATH=self.primary, REDUNDANCY_STORAGE_PATH=self.secondary
        )
        overrides.enable()
        self.addCleanup(overrides.disable)
        self.owner = get_user_model().objects.create_user(username="reviewer")
        self.client = Client(raise_request_exception=False)
        self.client.force_login(self.owner)

    def test_both_endpoints_require_authentication(self):
        anonymous: Any = Client()
        self.assertEqual(anonymous.get("/api/dashboard/").status_code, 403)
        self.assertEqual(anonymous.get("/api/dashboard/system/").status_code, 403)

    def test_real_storage_and_system_metrics_work(self):
        result = self.client.get("/api/dashboard/")
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json()["storage"]["primary"]["available"])
        self.assertTrue(result.json()["storage"]["redundancy"]["available"])
        self.assertEqual(result.json()["protection"]["status"], "not_implemented")
        self.assertEqual(result.json()["compression"]["status"], "not_implemented")
        result = self.client.get("/api/dashboard/system/")
        self.assertEqual(result.status_code, 200)
        self.assertGreater(result.json()["system"]["ram_total_bytes"], 0)

    def test_missing_storage_is_unavailable(self):
        with override_settings(PRIMARY_STORAGE_PATH=self.root / "missing"):
            result = self.client.get("/api/dashboard/")
        self.assertEqual(result.status_code, 200)
        details = result.json()["storage"]["primary"]
        self.assertFalse(details["available"])
        self.assertIsNone(details["total_bytes"])

    def test_non_directory_storage_is_unavailable(self):
        ordinary_file = self.root / "file.txt"
        ordinary_file.write_text("not a storage root")
        with override_settings(PRIMARY_STORAGE_PATH=ordinary_file):
            result = self.client.get("/api/dashboard/")
        self.assertEqual(result.status_code, 200)
        self.assertFalse(result.json()["storage"]["primary"]["available"])

    def test_failed_primary_read_keeps_secondary_metrics_available(self):
        from .dashboard_views import shutil

        original_usage = shutil.disk_usage

        def read_usage(path):
            if Path(path) == self.primary:
                raise OSError("simulated unreadable primary")
            return original_usage(path)

        with patch(
            "accounts.dashboard_views.shutil.disk_usage", side_effect=read_usage
        ):
            result = self.client.get("/api/dashboard/")
        self.assertEqual(result.status_code, 200)
        storage = result.json()["storage"]
        self.assertFalse(storage["primary"]["available"])
        self.assertIsNone(storage["primary"]["used_bytes"])
        self.assertTrue(storage["redundancy"]["available"])

    def test_unavailable_system_metrics_return_503(self):
        with patch(
            "accounts.dashboard_views.psutil.virtual_memory",
            side_effect=OSError("simulated metrics failure"),
        ):
            result = self.client.get("/api/dashboard/system/")
        self.assertEqual(result.status_code, 503)
        self.assertIn("error", result.json())

    def test_get_endpoints_reject_writes(self):
        self.assertEqual(self.client.post("/api/dashboard/").status_code, 405)
        self.assertEqual(self.client.post("/api/dashboard/system/").status_code, 405)

    def test_existing_account_routes_are_preserved(self):
        anonymous: Any = Client(enforce_csrf_checks=True)
        self.assertEqual(anonymous.get("/api/me/").status_code, 403)
        self.assertEqual(
            anonymous.post(
                "/api/login/",
                {"username": "reviewer", "password": "test-password"},
                content_type="application/json",
            ).status_code,
            403,
        )

    def test_account_session_can_access_dashboard(self):
        self.owner.set_password("test-password")
        self.owner.save(update_fields=["password"])
        browser: Any = Client(enforce_csrf_checks=True)
        browser.get("/admin/login/")
        token = browser.cookies["csrftoken"].value
        result = browser.post(
            "/api/login/",
            {"username": "reviewer", "password": "test-password"},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(result.status_code, 200)
        self.assertEqual(browser.get("/api/me/").json()["id"], self.owner.pk)
        self.assertEqual(browser.get("/api/dashboard/").status_code, 200)


class DashboardStorageSettingsTests(SimpleTestCase):
    def load_storage_settings(self, overrides=None):
        # Evaluate configuration only: no Django setup or database connection.
        with patch.dict(os.environ, {"MYSQL_PASSWORD": "isolated-settings-test-only"}):
            for name in (
                "PRIMARY_STORAGE_PATH",
                "REDUNDANCY_STORAGE_PATH",
                "VERSION_STORAGE_PATH",
            ):
                os.environ.pop(name, None)
            os.environ.update(overrides or {})
            return runpy.run_path(
                str(Path(__file__).resolve().parents[1] / "config/settings.py")
            )

    def test_dashboard_merge_preserves_existing_storage_defaults(self):
        configuration = self.load_storage_settings()
        storage = Path(__file__).resolve().parents[2] / "test-storage"
        self.assertEqual(
            Path(configuration["PRIMARY_STORAGE_PATH"]), storage / "primary"
        )
        self.assertEqual(
            Path(configuration["REDUNDANCY_STORAGE_PATH"]),
            storage / "secondary/redundancy",
        )
        self.assertEqual(
            Path(configuration["VERSION_STORAGE_PATH"]), storage / "secondary/versions"
        )

    def test_explicit_storage_locations_remain_supported(self):
        with TemporaryDirectory(prefix="arca-path-settings-") as directory:
            root = Path(directory)
            overrides = {
                "PRIMARY_STORAGE_PATH": str(root / "primary"),
                "REDUNDANCY_STORAGE_PATH": str(root / "copies"),
                "VERSION_STORAGE_PATH": str(root / "history"),
            }
            configuration = self.load_storage_settings(overrides)
            for name, value in overrides.items():
                self.assertEqual(Path(configuration[name]), Path(value))

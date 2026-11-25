# unittest initializes fixtures in setUp, rather than __init__.
# pyright: reportUninitializedInstanceVariable=false

import os
import runpy
import time
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

import zstandard
from django.contrib.auth import get_user_model
from django.db import DatabaseError
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from files.models import File, Folder
from storage.models import RedundantCopy
from versions.models import FileVersion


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

    def create_file(
        self,
        name,
        content,
        *,
        owner=None,
        folder=None,
        status="missing",
        compressed=False,
        deleted=False,
    ):
        owner = owner or self.owner
        digest = sha256(content).hexdigest()
        stored = File.objects.create(
            owner=owner,
            folder=folder,
            name=name,
            size_bytes=len(content),
            sha256=digest,
            deleted_at=timezone.now() if deleted else None,
        )
        version = FileVersion.objects.create(
            file=stored, version_number=1, size_bytes=len(content), sha256=digest
        )
        if status != "missing":
            relative_path = Path(f"user-{owner.pk}") / f"file-{stored.pk}" / "current.copy"
            representation = zstandard.compress(content) if compressed else content
            if status == "verified":
                path = self.secondary / relative_path
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(representation)
            RedundantCopy.objects.create(
                file=stored,
                version=version,
                relative_path=relative_path.as_posix(),
                verification_status=status,
                stored_size=len(representation) if status == "verified" else None,
                compression_algorithm="zstd" if compressed else None,
                verified_at=timezone.now() if status == "verified" else None,
            )
        return stored, version

    def test_both_endpoints_require_authentication(self):
        anonymous: Any = Client()
        self.assertEqual(anonymous.get("/api/dashboard/").status_code, 403)
        self.assertEqual(anonymous.get("/api/dashboard/system/").status_code, 403)

    def test_real_storage_and_system_metrics_work(self):
        result = self.client.get("/api/dashboard/")
        self.assertEqual(result.status_code, 200)
        data = result.json()
        self.assertTrue(data["storage"]["primary"]["available"])
        self.assertTrue(data["storage"]["redundancy"]["available"])
        self.assertEqual(data["scope"], "nas")
        self.assertIsNone(data["state"])
        self.assertIn("no active files", data["message"])
        self.assertEqual(
            data["protection"],
            {
                "total_bytes": 0,
                "percentage": None,
                "protected_bytes": 0,
                "unprotected_bytes": 0,
                "total_file_count": 0,
                "protected_file_count": 0,
                "unprotected_file_count": 0,
                "status": "ok",
            },
        )
        self.assertEqual(
            data["compression"],
            {
                "original_bytes": 0,
                "redundancy_bytes": 0,
                "space_saved_bytes": 0,
                "ratio": None,
                "status": "ok",
            },
        )
        self.assertEqual(data["unprotected"], {
            "global_file_count": 0, "accessible_file_count": 0, "preview": []
        })
        self.assertEqual(data["integrity"], {
            "last_completed_at": None,
            "last_result": None,
            "error_count": None,
            "status": "not_measured",
        })
        result = self.client.get("/api/dashboard/system/")
        self.assertEqual(result.status_code, 200)
        self.assertGreater(result.json()["system"]["ram_total_bytes"], 0)
        self.assertGreaterEqual(result.json()["system"]["uptime_seconds"], 0)

    def test_global_aggregates_use_active_current_originals_and_verified_copy_sizes(self):
        other = get_user_model().objects.create_user(username="other")
        compressed_content = b"a" * 1000
        compressed_file, _ = self.create_file(
            "compressed.txt", compressed_content, status="verified", compressed=True
        )
        self.create_file("other-raw.txt", b"0123456789", owner=other, status="verified")
        self.create_file("pending.txt", b"a" * 80, status="pending")
        self.create_file("failed-other.txt", b"b" * 60, owner=other, status="failed")
        self.create_file("deleted.txt", b"c" * 400, status="verified", deleted=True)

        folder = Folder.objects.create(owner=self.owner, name="nested")
        newer_file, old = self.create_file("replaced.txt", b"a" * 500, folder=folder)
        newer_content = b"new bytes"
        newer_digest = sha256(newer_content).hexdigest()
        FileVersion.objects.create(
            file=newer_file,
            version_number=2,
            previous_version=old,
            size_bytes=len(newer_content),
            sha256=newer_digest,
        )
        newer_file.size_bytes = len(newer_content)
        newer_file.sha256 = newer_digest
        newer_file.save(update_fields=["size_bytes", "sha256"])

        result = self.client.get("/api/dashboard/")
        self.assertEqual(result.status_code, 200)
        data = result.json()
        protected_bytes = 1010
        unprotected_bytes = 80 + 60 + len(newer_content)
        total_bytes = protected_bytes + unprotected_bytes
        stored_bytes = RedundantCopy.objects.get(file=compressed_file).stored_size + 10
        self.assertEqual(data["state"], "needs_attention")
        self.assertIn("3 files need attention", data["message"])
        self.assertEqual(data["protection"], {
            "total_bytes": total_bytes,
            "protected_bytes": protected_bytes,
            "unprotected_bytes": unprotected_bytes,
            "percentage": round(100 * protected_bytes / total_bytes, 2),
            "total_file_count": 5,
            "protected_file_count": 2,
            "unprotected_file_count": 3,
            "status": "ok",
        })
        self.assertEqual(data["compression"], {
            "original_bytes": protected_bytes,
            "redundancy_bytes": stored_bytes,
            "space_saved_bytes": protected_bytes - stored_bytes,
            "ratio": round(protected_bytes / stored_bytes, 3),
            "status": "ok",
        })
        self.assertEqual(data["unprotected"]["global_file_count"], 3)
        self.assertEqual(data["unprotected"]["accessible_file_count"], 2)
        self.assertEqual(
            [item["name"] for item in data["unprotected"]["preview"]],
            ["pending.txt", "replaced.txt"],
        )
        self.assertNotContains(result, "failed-other.txt")
        self.assertNotContains(result, "other-raw.txt")

    def test_preview_is_limited_to_three_largest_owned_files(self):
        other = get_user_model().objects.create_user(username="other")
        self.create_file("private.txt", b"a" * 100, owner=other)
        for i in range(5):
            self.create_file(f"own-{i}.txt", b"b" * i)
        data = self.client.get("/api/dashboard/").json()["unprotected"]
        self.assertEqual(data["global_file_count"], 6)
        self.assertEqual(data["accessible_file_count"], 5)
        self.assertEqual(
            [item["name"] for item in data["preview"]],
            ["own-4.txt", "own-3.txt", "own-2.txt"],
        )

    def test_stale_missing_and_size_mismatched_copies_remain_unprotected(self):
        stale, old = self.create_file("stale.txt", b"old", status="verified")
        FileVersion.objects.create(
            file=stale,
            version_number=2,
            previous_version=old,
            size_bytes=3,
            sha256=sha256(b"new").hexdigest(),
        )
        stale.sha256 = sha256(b"new").hexdigest()
        stale.save(update_fields=["sha256"])
        gone, _ = self.create_file("gone.txt", b"a" * 6, status="verified")
        wrong_size, _ = self.create_file("size.txt", b"a" * 10, status="verified")
        gone_path = self.secondary / RedundantCopy.objects.get(file=gone).relative_path
        wrong_path = self.secondary / RedundantCopy.objects.get(file=wrong_size).relative_path
        gone_path.unlink()
        wrong_path.write_bytes(b"too short")

        data = self.client.get("/api/dashboard/").json()
        self.assertEqual(data["state"], "needs_attention")
        self.assertEqual(data["protection"]["protected_bytes"], 0)
        self.assertEqual(data["protection"]["unprotected_bytes"], 19)
        self.assertEqual(data["protection"]["percentage"], 0)
        self.assertIsNone(data["compression"]["ratio"])
        self.assertEqual(
            [item["verification_status"] for item in data["unprotected"]["preview"]],
            ["failed", "missing", "missing"],
        )

    def test_zero_byte_unprotected_file_changes_state_even_with_full_byte_protection(self):
        self.create_file("protected.txt", b"full", status="verified")
        self.create_file("empty.txt", b"", status="pending")
        data = self.client.get("/api/dashboard/").json()
        self.assertEqual(data["protection"]["percentage"], 100)
        self.assertEqual(data["protection"]["unprotected_bytes"], 0)
        self.assertEqual(data["protection"]["unprotected_file_count"], 1)
        self.assertEqual(data["state"], "needs_attention")
        self.assertIn("1 file needs attention", data["message"])

    def test_all_verified_zero_byte_files_have_no_percentage_or_ratio(self):
        self.create_file("empty.txt", b"", status="verified")
        data = self.client.get("/api/dashboard/").json()
        self.assertEqual(data["state"], "all_protected")
        self.assertEqual(data["protection"]["protected_file_count"], 1)
        self.assertIsNone(data["protection"]["percentage"])
        self.assertIsNone(data["compression"]["ratio"])
        self.assertEqual(data["compression"]["space_saved_bytes"], 0)

    def test_full_secondary_filesystem_does_not_invalidate_verified_copies(self):
        from .views import shutil

        self.create_file("protected.txt", b"full", status="verified")
        original_usage = shutil.disk_usage

        def read_usage(path):
            usage = original_usage(path)
            return type(usage)(usage.total, usage.total, 0) if path == self.secondary else usage

        with patch("dashboard.views.shutil.disk_usage", side_effect=read_usage):
            response = self.client.get("/api/dashboard/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["storage"]["redundancy"]["free_bytes"], 0)
        self.assertEqual(data["state"], "all_protected")
        self.assertEqual(data["protection"]["percentage"], 100)
        self.assertEqual(data["compression"]["ratio"], 1)

    def test_unavailable_redundancy_does_not_report_false_totals(self):
        self.create_file("active.txt", b"hello", status="verified")
        with override_settings(REDUNDANCY_STORAGE_PATH=self.root / "missing"):
            response = self.client.get("/api/dashboard/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["storage"]["primary"]["available"])
        self.assertFalse(data["storage"]["redundancy"]["available"])
        self.assertEqual(data["protection"]["total_bytes"], 5)
        self.assertEqual(data["protection"]["total_file_count"], 1)
        self.assertIsNone(data["state"])
        self.assertIn("temporarily unavailable", data["message"])
        self.assertEqual(data["protection"]["status"], "unavailable")
        self.assertIsNone(data["protection"]["protected_bytes"])
        self.assertIsNone(data["protection"]["unprotected_bytes"])
        self.assertIsNone(data["compression"]["original_bytes"])
        self.assertIsNone(data["unprotected"]["preview"])

    def test_unavailable_copy_measurement_does_not_extrapolate_from_other_files(self):
        self.create_file("protected.txt", b"hello", status="verified")
        self.create_file("missing.txt", b"hi")
        with patch("storage.services.get_redundant_copy_paths", side_effect=OSError("unreadable")):
            response = self.client.get("/api/dashboard/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["protection"]["total_bytes"], 7)
        self.assertEqual(data["protection"]["status"], "unavailable")
        self.assertIsNone(data["protection"]["percentage"])
        self.assertIsNone(data["unprotected"]["global_file_count"])

    def test_unavailable_database_measurement_keeps_disk_usage_available(self):
        with patch(
            "dashboard.services.File.objects.filter", side_effect=DatabaseError("unavailable")
        ):
            response = self.client.get("/api/dashboard/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["storage"]["primary"]["available"])
        self.assertEqual(data["protection"]["status"], "unavailable")
        self.assertIsNone(data["protection"]["total_bytes"])
        self.assertIsNone(data["state"])

    def test_system_reports_os_uptime_independently_of_module_uptime(self):
        now = time.time()
        with (
            patch("dashboard.views.time.time", return_value=now),
            patch("dashboard.views.psutil.boot_time", return_value=now - 86400),
            patch("dashboard.views.PROCESS_STARTED_AT", now - 60),
        ):
            data = self.client.get("/api/dashboard/system/").json()["system"]
        self.assertEqual(data["uptime_seconds"], 86400)
        self.assertEqual(data["process_uptime_seconds"], 60)

    def test_missing_storage_is_unavailable(self):
        with override_settings(PRIMARY_STORAGE_PATH=self.root / "missing"):
            result = self.client.get("/api/dashboard/")
        self.assertEqual(result.status_code, 200)
        details = result.json()["storage"]["primary"]
        self.assertFalse(details["available"])
        self.assertIsNone(details["total_bytes"])

    def test_unconfigured_storage_is_unavailable(self):
        with override_settings(PRIMARY_STORAGE_PATH=None):
            result = self.client.get("/api/dashboard/")
        self.assertEqual(result.status_code, 200)
        details = result.json()["storage"]["primary"]
        self.assertFalse(details["configured"])
        self.assertFalse(details["available"])
        self.assertIsNone(details["path"])

    def test_non_directory_storage_is_unavailable(self):
        ordinary_file = self.root / "file.txt"
        ordinary_file.write_text("not a storage root")
        with override_settings(PRIMARY_STORAGE_PATH=ordinary_file):
            result = self.client.get("/api/dashboard/")
        self.assertEqual(result.status_code, 200)
        self.assertFalse(result.json()["storage"]["primary"]["available"])

    def test_failed_primary_read_keeps_secondary_metrics_available(self):
        from .views import shutil

        original_usage = shutil.disk_usage

        def read_usage(path):
            if Path(path) == self.primary:
                raise OSError("simulated unreadable primary")
            return original_usage(path)

        with patch("dashboard.views.shutil.disk_usage", side_effect=read_usage):
            result = self.client.get("/api/dashboard/")
        self.assertEqual(result.status_code, 200)
        storage = result.json()["storage"]
        self.assertFalse(storage["primary"]["available"])
        self.assertIsNone(storage["primary"]["used_bytes"])
        self.assertTrue(storage["redundancy"]["available"])

    def test_unavailable_system_metrics_return_503(self):
        with patch(
            "dashboard.views.psutil.virtual_memory",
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
        browser.get("/api/csrf/")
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

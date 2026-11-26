# unittest initializes fixtures in setUp, rather than __init__.
# pyright: reportUninitializedInstanceVariable=false

import base64
import json
from typing import Any

from django.contrib.auth import get_user_model
from django.test import Client, TestCase

from .models import LoginAttemptWindow


class AccountApiTests(TestCase):
    # Django's dynamic test client needs django-stubs to infer response types.
    client: Any

    def setUp(self):
        self.owner = get_user_model().objects.create_user(
            username="reviewer", password="test-password"
        )
        self.client = Client(enforce_csrf_checks=True, raise_request_exception=False)

    def csrf_headers(self):
        response = self.client.get("/admin/login/")
        self.assertEqual(response.status_code, 200)
        return {"HTTP_X_CSRFTOKEN": self.client.cookies["csrftoken"].value}

    def test_login_rejects_missing_csrf_token(self):
        result = self.client.post(
            "/api/login/",
            {"username": "reviewer", "password": "test-password"},
            content_type="application/json",
        )
        self.assertEqual(result.status_code, 403)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertFalse(LoginAttemptWindow.objects.exists())

    def test_login_rejects_untrusted_origin_even_with_token(self):
        result = self.client.post(
            "/api/login/",
            {"username": "reviewer", "password": "test-password"},
            content_type="application/json",
            HTTP_ORIGIN="https://untrusted.example",
            **self.csrf_headers(),
        )
        self.assertEqual(result.status_code, 403)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_session_login_profile_and_logout(self):
        result = self.client.post(
            "/api/login/",
            {"username": "reviewer", "password": "test-password"},
            content_type="application/json",
            **self.csrf_headers(),
        )
        self.assertEqual(result.status_code, 200)
        result = self.client.get("/api/me/")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["id"], self.owner.pk)
        self.assertNotIn("password", result.json())
        self.assertEqual(self.client.post("/api/logout/").status_code, 403)
        token = self.client.cookies["csrftoken"].value
        self.assertEqual(
            self.client.post("/api/logout/", HTTP_X_CSRFTOKEN=token).status_code, 200
        )
        self.assertEqual(self.client.get("/api/me/").status_code, 403)

    def test_non_object_login_bodies_return_400(self):
        headers = self.csrf_headers()
        for body in ([], ["unexpected"], None, "unexpected", 12, True):
            with self.subTest(body=body):
                result = self.client.post(
                    "/api/login/",
                    json.dumps(body),
                    content_type="application/json",
                    **headers,
                )
                self.assertEqual(result.status_code, 400)
                self.assertNotIn("_auth_user_id", self.client.session)

    def test_missing_or_non_text_credentials_return_400(self):
        headers = self.csrf_headers()
        for body in (
            {},
            {"username": "reviewer"},
            {"username": [], "password": "test-password"},
            {"username": "reviewer", "password": None},
            {"username": "reviewer", "password": []},
            {"username": "reviewer", "password": ""},
        ):
            with self.subTest(body=body):
                result = self.client.post(
                    "/api/login/", body, content_type="application/json", **headers
                )
                self.assertEqual(result.status_code, 400)

    def test_invalid_credentials_do_not_create_a_session(self):
        result = self.client.post(
            "/api/login/",
            {"username": "reviewer", "password": "incorrect"},
            content_type="application/json",
            **self.csrf_headers(),
        )
        self.assertEqual(result.status_code, 401)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_returns_retry_after_when_the_username_and_ip_are_blocked(self):
        headers = self.csrf_headers()
        for _ in range(5):
            result = self.client.post(
                "/api/login/",
                {"username": "reviewer", "password": "incorrect"},
                content_type="application/json",
                **headers,
            )
            self.assertEqual(result.status_code, 401)

        result = self.client.post(
            "/api/login/",
            {"username": "reviewer", "password": "test-password"},
            content_type="application/json",
            **headers,
        )
        self.assertEqual(result.status_code, 429)
        self.assertTrue(0 < int(result["Retry-After"]) <= 300)
        self.assertNotIn("_auth_user_id", self.client.session)

        result = self.client.post(
            "/api/login/",
            {"username": "reviewer", "password": "test-password"},
            content_type="application/json",
            REMOTE_ADDR="127.0.0.2",
            **headers,
        )
        self.assertEqual(result.status_code, 200)

    def test_inactive_account_cannot_log_in(self):
        self.owner.is_active = False
        self.owner.save(update_fields=["is_active"])
        result = self.client.post(
            "/api/login/",
            {"username": "reviewer", "password": "test-password"},
            content_type="application/json",
            **self.csrf_headers(),
        )
        self.assertEqual(result.status_code, 401)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_anonymous_profile_and_logout_are_rejected(self):
        self.assertEqual(self.client.get("/api/me/").status_code, 403)
        self.assertEqual(
            self.client.post("/api/logout/", **self.csrf_headers()).status_code, 403
        )

    def test_login_keeps_existing_form_support(self):
        result = self.client.post(
            "/api/login/",
            {"username": "reviewer", "password": "test-password"},
            **self.csrf_headers(),
        )
        self.assertEqual(result.status_code, 200)


from django.core.files.uploadedfile import SimpleUploadedFile

from storage.test_utils import StorageTestCase


class AccountFilesIntegrationTests(StorageTestCase):
    def test_password_authorization_does_not_replace_a_session(self):
        self.owner.set_password("integration-test-password")
        self.owner.save(update_fields=["password"])
        credentials = base64.b64encode(
            f"{self.owner.username}:integration-test-password".encode()
        ).decode()
        browser: Any = Client(enforce_csrf_checks=True)
        headers = {"HTTP_AUTHORIZATION": f"Basic {credentials}"}

        for path in (
            "/api/me/",
            "/api/me/quota/",
            "/api/dashboard/",
            "/api/dashboard/system/",
        ):
            with self.subTest(path=path):
                self.assertEqual(browser.get(path, **headers).status_code, 403)
        self.assertEqual(browser.post("/api/logout/", **headers).status_code, 403)
        self.assertNotIn("sessionid", browser.cookies)

    def test_upload_requires_the_csrf_token_rotated_by_api_login(self):
        self.owner.set_password("integration-test-password")
        self.owner.save(update_fields=["password"])
        browser: Any = Client(enforce_csrf_checks=True)
        self.assertEqual(browser.get("/api/csrf/").status_code, 200)
        before = browser.cookies["csrftoken"].value
        response = browser.post(
            "/api/login/",
            {"username": self.owner.username, "password": "integration-test-password"},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=before,
        )
        self.assertEqual(response.status_code, 200)
        after = browser.cookies["csrftoken"].value
        self.assertNotEqual(before, after)

        for token in (None, before):
            headers = {"HTTP_X_CSRFTOKEN": token} if token else {}
            response = browser.post(
                "/api/files/",
                {"file": SimpleUploadedFile("csrf.txt", b"owned content")},
                **headers,
            )
            self.assertEqual(response.status_code, 403)
            self.assertEqual(browser.get("/api/files/").json()["files"], [])

        response = browser.post(
            "/api/files/",
            {"file": SimpleUploadedFile("csrf.txt", b"owned content")},
            HTTP_X_CSRFTOKEN=after,
        )
        self.assertEqual(response.status_code, 201)

    def test_session_flows_across_account_files_and_dashboard(self):
        self.owner.set_password("integration-test-password")
        self.owner.save(update_fields=["password"])
        browser: Any = Client(enforce_csrf_checks=True)
        self.assertEqual(browser.get("/api/files/").status_code, 401)
        browser.get("/admin/login/")
        token = browser.cookies["csrftoken"].value
        response = browser.post(
            "/api/login/",
            {"username": self.owner.username, "password": "integration-test-password"},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(browser.get("/api/me/").json()["id"], self.owner.pk)
        token = browser.cookies["csrftoken"].value
        response = browser.post(
            "/api/files/",
            {"file": SimpleUploadedFile("integration.txt", b"owned content")},
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(len(browser.get("/api/files/").json()["files"]), 1)
        self.assertEqual(browser.get("/api/dashboard/").status_code, 200)
        self.assertEqual(browser.get("/api/dashboard/system/").status_code, 200)
        self.assertEqual(
            browser.post("/api/logout/", HTTP_X_CSRFTOKEN=token).status_code, 200
        )
        self.assertEqual(browser.get("/api/files/").status_code, 401)
        self.assertEqual(browser.get("/api/me/").status_code, 403)
        self.assertEqual(browser.get("/api/dashboard/").status_code, 403)


class CsrfBootstrapTests(TestCase):
    def test_anonymous_bootstrap_sets_cookie_without_authenticating(self):
        client = Client(enforce_csrf_checks=True)
        response = client.get("/api/csrf/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"message": "CSRF cookie ready."})
        self.assertTrue(client.cookies["csrftoken"].value)
        self.assertNotIn("sessionid", response.cookies)
        self.assertNotIn("_auth_user_id", client.session)
        self.assertEqual(client.get("/api/me/").status_code, 403)
        self.assertEqual(client.post("/api/csrf/").status_code, 405)

    def test_api_cookie_bootstraps_login_and_rotation_for_protected_writes(self):
        get_user_model().objects.create_user(
            username="reviewer", password="test-password"
        )
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.get("/api/csrf/").status_code, 200)
        before = client.cookies["csrftoken"].value
        self.assertEqual(
            client.post(
                "/api/login/",
                {"username": "reviewer", "password": "test-password"},
                content_type="application/json",
            ).status_code,
            403,
        )
        response = client.post(
            "/api/login/",
            {"username": "reviewer", "password": "test-password"},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=before,
        )
        self.assertEqual(response.status_code, 200)
        after = client.cookies["csrftoken"].value
        self.assertNotEqual(before, after)
        self.assertEqual(
            client.post("/api/logout/", HTTP_X_CSRFTOKEN=before).status_code, 403
        )
        self.assertEqual(
            client.post("/api/logout/", HTTP_X_CSRFTOKEN=after).status_code, 200
        )

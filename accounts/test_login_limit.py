from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connections
from django.test import (
    RequestFactory,
    TestCase,
    TransactionTestCase,
    skipUnlessDBFeature,
)
from django.utils import timezone

from .limit import authenticate_with_limit
from .models import LoginAttemptWindow


def attempt(password, username="limit-review", ip="127.0.0.1"):
    request = RequestFactory().post("/api/login/", REMOTE_ADDR=ip)
    return authenticate_with_limit(request, username, password)


class LoginLimiterTests(TestCase):
    def setUp(self):
        get_user_model().objects.create_user(
            username="limit-review", password="test-only-password"
        )

    def test_fifth_failure_counts_and_the_next_attempt_is_blocked_until_expiry(self):
        start = timezone.now()
        with patch("accounts.limit.timezone.now", return_value=start):
            for _ in range(5):
                self.assertEqual(attempt("wrong"), (None, None))
            self.assertEqual(attempt("test-only-password"), (None, 300))

        with patch("accounts.limit.timezone.now", return_value=start + timedelta(seconds=298)):
            self.assertEqual(attempt("wrong"), (None, 2))
        self.assertEqual(LoginAttemptWindow.objects.get().failed_attempts, 5)

        with patch("accounts.limit.timezone.now", return_value=start + timedelta(minutes=5)):
            self.assertEqual(attempt("wrong"), (None, None))
        self.assertEqual(LoginAttemptWindow.objects.get().failed_attempts, 1)

    def test_success_clears_failures_and_other_pairs_are_independent(self):
        for _ in range(4):
            self.assertEqual(attempt("wrong"), (None, None))
        user, retry_after = attempt("test-only-password")
        assert user is not None
        self.assertEqual(user.get_username(), "limit-review")
        self.assertIsNone(retry_after)
        self.assertEqual(LoginAttemptWindow.objects.get().failed_attempts, 0)

        for _ in range(5):
            self.assertEqual(attempt("wrong"), (None, None))
        self.assertIsNotNone(attempt("wrong")[1])
        other_ip_user, retry_after = attempt("test-only-password", ip="127.0.0.2")
        self.assertEqual(other_ip_user, user)
        self.assertIsNone(retry_after)
        self.assertEqual(attempt("wrong", username="different-user"), (None, None))


class ConcurrentLoginLimiterTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_six_simultaneous_failures_share_one_counter(self):
        get_user_model().objects.create_user(username="limit-review", password="test-only-password")
        start = Barrier(6, timeout=10)

        def worker():
            close_old_connections()
            try:
                start.wait()
                return attempt("wrong")[1]
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=6) as executor:
            results = [executor.submit(worker) for _ in range(6)]
            waits = [result.result(timeout=20) for result in results]

        self.assertEqual(waits.count(None), 5)
        self.assertEqual(sum(value is not None and 0 < value <= 300 for value in waits), 1)
        self.assertEqual(LoginAttemptWindow.objects.get().failed_attempts, 5)

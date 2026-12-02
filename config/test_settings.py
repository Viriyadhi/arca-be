"""Isolated tests without the application database or real storage.

Run: .venv/bin/python manage.py test --settings=config.test_settings
SQLite verifies flows and constraints, but not MySQL row locking.
"""

import os
from pathlib import Path

from django.db.backends.signals import connection_created

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = "only-for-isolated-automated-tests"
DEBUG = False
ALLOWED_HOSTS = ["testserver"]
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
}
ROOT_URLCONF = "config.urls"
ALLOCATABLE_STORAGE_BYTES = 0
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "quotas",
    "files",
    "versions",
    "storage",
    "dashboard",
    "rest_framework",
]
MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "files.middleware.FileUploadCsrfMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
STATIC_URL = "static/"
DATABASES: dict[str, dict[str, object]] = {
    "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}
}
# Only use an isolated disposable instance: Django creates/deletes a test DB.
if test_socket := os.environ.get("ARCA_TEST_MYSQL_SOCKET"):
    DATABASES["default"] = {
        "ENGINE": "django.db.backends.mysql",
        "NAME": "arca_isolated_tests",
        "USER": "root",
        "HOST": test_socket,
        "OPTIONS": {
            "charset": "utf8mb4",
            "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
        },
    }
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
# Filesystem tests override these with their own TemporaryDirectory.
PRIMARY_STORAGE_PATH = None
VERSION_STORAGE_PATH = None
REDUNDANCY_STORAGE_PATH = None
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"null": {"class": "logging.NullHandler"}},
    "loggers": {
        name: {"handlers": ["null"], "propagate": False}
        for name in (
            "files",
            "storage",
            "versions",
            "django.request",
            "django.security",
        )
    },
}


def register_test_collation(sender, connection, **kwargs):
    if connection.vendor == "sqlite":
        connection.connection.create_collation(
            "utf8mb4_0900_bin", lambda left, right: (left > right) - (left < right)
        )


connection_created.connect(register_test_collation, weak=False)

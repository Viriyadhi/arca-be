import os

from .settings import *

DEBUG = False
SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

DATABASES["default"]["NAME"] = os.environ["MYSQL_DATABASE"]
DATABASES["default"]["USER"] = os.environ["MYSQL_USER"]

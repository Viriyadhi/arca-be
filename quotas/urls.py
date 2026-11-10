from django.urls import path

from .views import my_quota_view

urlpatterns = [
    path("me/quota/", my_quota_view),
]
from django.urls import path

from .views import dashboard_system_view, dashboard_view

urlpatterns = [
    path("", dashboard_view, name="dashboard"),
    path("system/", dashboard_system_view, name="dashboard-system"),
]

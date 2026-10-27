from django.urls import path
from .dashboard_views import (
    dashboard_view,
    dashboard_system_view,
)

urlpatterns = [
    path("dashboard/", dashboard_view, name="dashboard"),
    path(
        "dashboard/system/",
        dashboard_system_view,
        name="dashboard-system",
    ),
]
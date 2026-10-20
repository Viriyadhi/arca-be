from django.urls import path
from .views import login_view, logout_view, me_view
from .dashboard_views import (
    dashboard_view,
    dashboard_system_view,
)

urlpatterns = [
    path("login/", login_view),
    path("logout/", logout_view),
    path("me/", me_view),

    path("dashboard/", dashboard_view, name="dashboard"),
    path(
        "dashboard/system/",
        dashboard_system_view,
        name="dashboard-system",
    ),
]
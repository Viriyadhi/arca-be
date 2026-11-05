from django.urls import path

from .dashboard_views import dashboard_system_view, dashboard_view
from .views import login_view, logout_view, me_view

urlpatterns = [
    path("login/", login_view),
    path("logout/", logout_view),
    path("me/", me_view),
    path("dashboard/", dashboard_view, name="dashboard"),
    path("dashboard/system/", dashboard_system_view, name="dashboard-system"),
]

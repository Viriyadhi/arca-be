from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .services import get_user_quota, get_user_quota_usage


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_quota_view(request):
    quota = get_user_quota(request.user)
    used_bytes = get_user_quota_usage(request.user)

    return Response(
        {
            "limit_bytes": quota.quota_bytes,
            "used_bytes": used_bytes,
            "remaining_bytes": max(quota.quota_bytes - used_bytes, 0),
        }
    )
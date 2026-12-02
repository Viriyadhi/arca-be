import logging

from django.core.exceptions import ValidationError
from django.db import DatabaseError
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .services import get_user_quota, get_user_quota_usage

logger = logging.getLogger(__name__)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_quota_view(request):
    try:
        quota = get_user_quota(request.user)
        used_bytes = get_user_quota_usage(request.user)
    except ValidationError as error:
        return Response(
            {"code": "quota_not_configured", "detail": error.messages[0]}, status=400
        )
    except DatabaseError:
        logger.exception("The user's quota could not be loaded.")
        return Response(
            {"detail": "Your storage quota is temporarily unavailable."}, status=503
        )

    return Response(
        {
            "limit_bytes": quota.quota_bytes,
            "used_bytes": used_bytes,
            "remaining_bytes": max(quota.quota_bytes - used_bytes, 0),
        }
    )

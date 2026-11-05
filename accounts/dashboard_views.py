import logging
import shutil
import time
from pathlib import Path

import psutil
from django.conf import settings
from django.http import JsonResponse
from django.utils import timezone
from rest_framework.decorators import (
    api_view,
    permission_classes,
)
from rest_framework.permissions import IsAuthenticated

PROCESS_STARTED_AT = time.time()
logger = logging.getLogger(__name__)


def get_disk_usage(path):
    path = Path(path)
    unavailable = {
        "configured": True,
        "available": False,
        "path": str(path),
        "total_bytes": None,
        "used_bytes": None,
        "free_bytes": None,
        "used_percent": None,
    }
    try:
        if not path.is_dir():
            return unavailable
        usage = shutil.disk_usage(path)
    except OSError:
        logger.warning("Storage usage is temporarily unavailable.", exc_info=True)
        return unavailable

    return {
        "configured": True,
        "available": True,
        "path": str(path),
        "total_bytes": usage.total,
        "used_bytes": usage.used,
        "free_bytes": usage.free,
        "used_percent": round(usage.used / usage.total * 100, 2) if usage.total else 0,
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def dashboard_view(request):
    primary = get_disk_usage(settings.PRIMARY_STORAGE_PATH)
    redundancy = get_disk_usage(settings.REDUNDANCY_STORAGE_PATH)

    return JsonResponse(
        {
            "generated_at": timezone.now().isoformat(),
            "storage": {
                "primary": primary,
                "redundancy": redundancy,
            },
            "protection": {
                "percentage": None,
                "protected_bytes": None,
                "unprotected_bytes": None,
                "status": "not_implemented",
            },
            "compression": {
                "original_bytes": None,
                "redundancy_bytes": None,
                "space_saved_bytes": None,
                "ratio": None,
                "status": "not_implemented",
            },
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def dashboard_system_view(request):
    try:
        memory = psutil.virtual_memory()
        cpu_percent = psutil.cpu_percent(interval=0.1)
    except (OSError, psutil.Error):
        logger.warning("System metrics are temporarily unavailable.", exc_info=True)
        return JsonResponse(
            {"error": "System metrics are temporarily unavailable."}, status=503
        )

    return JsonResponse(
        {
            "generated_at": timezone.now().isoformat(),
            "system": {
                "cpu_percent": cpu_percent,
                "ram_used_bytes": memory.used,
                "ram_total_bytes": memory.total,
                "ram_percent": memory.percent,
                "process_uptime_seconds": int(time.time() - PROCESS_STARTED_AT),
            },
        }
    )

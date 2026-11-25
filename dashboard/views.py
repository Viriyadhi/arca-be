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

from .services import get_file_statistics

PROCESS_STARTED_AT = time.time()
logger = logging.getLogger(__name__)


def get_disk_usage(path):
    unavailable = {
        "configured": path is not None,
        "available": False,
        "path": str(path) if path is not None else None,
        "total_bytes": None,
        "used_bytes": None,
        "free_bytes": None,
        "used_percent": None,
    }
    if path is None:
        return unavailable
    path = Path(path)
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
        "used_percent": round(usage.used / usage.total * 100, 2) if usage.total else None,
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def dashboard_view(request):
    primary = get_disk_usage(settings.PRIMARY_STORAGE_PATH)
    redundancy = get_disk_usage(settings.REDUNDANCY_STORAGE_PATH)
    statistics = get_file_statistics(
        request.user.pk, redundancy_available=redundancy["available"]
    )
    username = request.user.get_username()
    if statistics["protection"]["status"] == "unavailable":
        message = f"Hello, {username}. Protection information is temporarily unavailable."
    elif statistics["state"] is None:
        message = f"Hello, {username}. There are no active files yet."
    elif statistics["state"] == "all_protected":
        message = f"Hello, {username}. All current files are protected."
    else:
        count = statistics["protection"]["unprotected_file_count"]
        file_wording = "file needs" if count == 1 else "files need"
        message = f"Hello, {username}. {count} {file_wording} attention."

    return JsonResponse(
        {
            "scope": "nas",
            "generated_at": timezone.now().isoformat(),
            "message": message,
            "storage": {
                "primary": primary,
                "redundancy": redundancy,
            },
            **statistics,
            "integrity": {
                "last_completed_at": None,
                "last_result": None,
                "error_count": None,
                "status": "not_measured",
            },
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def dashboard_system_view(request):
    try:
        memory = psutil.virtual_memory()
        cpu_percent = psutil.cpu_percent(interval=0.1)
        boot_time = psutil.boot_time()
    except (OSError, psutil.Error):
        logger.warning("System metrics are temporarily unavailable.", exc_info=True)
        return JsonResponse(
            {"error": "System metrics are temporarily unavailable."}, status=503
        )

    now = time.time()
    return JsonResponse(
        {
            "scope": "nas",
            "generated_at": timezone.now().isoformat(),
            "system": {
                "cpu_percent": cpu_percent,
                "ram_used_bytes": memory.used,
                "ram_total_bytes": memory.total,
                "ram_percent": memory.percent,
                "uptime_seconds": max(0, int(now - boot_time)),
                "process_uptime_seconds": int(now - PROCESS_STARTED_AT),
            },
        }
    )

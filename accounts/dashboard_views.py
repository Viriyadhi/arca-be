
import time
import shutil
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


def get_disk_usage(path):
    path = Path(path)

    if not path.exists():
        return {
            "configured": True,
            "available": False,
            "path": str(path),
            "total_bytes": None,
            "used_bytes": None,
            "free_bytes": None,
            "used_percent": None,
        }

    usage = shutil.disk_usage(path)

    return {
        "configured": True,
        "available": True,
        "path": str(path),
        "total_bytes": usage.total,
        "used_bytes": usage.used,
        "free_bytes": usage.free,
        "used_percent": round(
            usage.used / usage.total * 100, 2
        ) if usage.total else 0,
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def dashboard_view(request):
    primary = get_disk_usage(
        settings.PRIMARY_STORAGE_PATH
    )
    redundancy = get_disk_usage(
        settings.REDUNDANCY_STORAGE_PATH
    )

    return JsonResponse({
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
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def dashboard_system_view(request):
    memory = psutil.virtual_memory()

    return JsonResponse({
        "generated_at": timezone.now().isoformat(),

        "system": {
            "cpu_percent": psutil.cpu_percent(
                interval=0.1
            ),
            "ram_used_bytes": memory.used,
            "ram_total_bytes": memory.total,
            "ram_percent": memory.percent,
            "process_uptime_seconds": int(
                time.time() - PROCESS_STARTED_AT
            ),
        },
    })

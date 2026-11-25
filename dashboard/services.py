import logging
from pathlib import PurePosixPath
from typing import cast

from django.db import DatabaseError
from django.db.models import OuterRef, Subquery

from files.models import File
from storage.services import get_file_protection
from versions.models import FileVersion

logger = logging.getLogger(__name__)
PREVIEW_LIMIT = 3


def unavailable_statistics(total_bytes=None, total_file_count=None):
    return {
        "state": None,
        "protection": {
            "total_bytes": total_bytes,
            "percentage": None,
            "protected_bytes": None,
            "unprotected_bytes": None,
            "total_file_count": total_file_count,
            "protected_file_count": None,
            "unprotected_file_count": None,
            "status": "unavailable",
        },
        "compression": {
            "original_bytes": None,
            "redundancy_bytes": None,
            "space_saved_bytes": None,
            "ratio": None,
            "status": "unavailable",
        },
        "unprotected": {
            "global_file_count": None,
            "accessible_file_count": None,
            "preview": None,
        },
    }


def get_file_statistics(owner_id, *, redundancy_available):
    latest_version = FileVersion.objects.filter(file_id=OuterRef("pk")).order_by(
        "-version_number"
    )
    try:
        files = (
            File.objects.filter(deleted_at__isnull=True)
            .select_related("redundant_copy")
            .annotate(current_version_id=Subquery(latest_version.values("pk")[:1]))
            .order_by("-size_bytes", "pk")
        )

        total_bytes = protected_bytes = redundancy_bytes = 0
        total_file_count = protected_file_count = accessible_file_count = 0
        unavailable = False
        preview = []

        for stored_file in files.iterator():
            size_bytes = cast(int, stored_file.size_bytes)
            total_bytes += size_bytes
            total_file_count += 1

            if not redundancy_available:
                unavailable = True
                continue

            current_version_id = cast(
                int | None, getattr(stored_file, "current_version_id", None)
            )
            protection = get_file_protection(stored_file, current_version_id)
            if protection["verification_status"] == "unavailable":
                unavailable = True
                continue

            if protection["is_protected"]:
                protected_bytes += size_bytes
                redundancy_bytes += cast(int, protection["stored_size_bytes"])
                protected_file_count += 1
            elif stored_file.owner_id == owner_id:
                accessible_file_count += 1
                if len(preview) < PREVIEW_LIMIT:
                    filename = cast(str, stored_file.name)
                    preview.append(
                        {
                            "id": stored_file.pk,
                            "name": filename,
                            "extension": PurePosixPath(filename).suffix[1:] or None,
                            "size_bytes": size_bytes,
                            "verification_status": protection["verification_status"],
                        }
                    )
    except DatabaseError:
        logger.warning("Dashboard file statistics are temporarily unavailable.", exc_info=True)
        return unavailable_statistics()

    if unavailable:
        return unavailable_statistics(total_bytes, total_file_count)

    unprotected_file_count = total_file_count - protected_file_count
    state = None
    if total_file_count:
        state = "needs_attention" if unprotected_file_count else "all_protected"

    return {
        "state": state,
        "protection": {
            "total_bytes": total_bytes,
            "percentage": round(100 * protected_bytes / total_bytes, 2) if total_bytes else None,
            "protected_bytes": protected_bytes,
            "unprotected_bytes": total_bytes - protected_bytes,
            "total_file_count": total_file_count,
            "protected_file_count": protected_file_count,
            "unprotected_file_count": unprotected_file_count,
            "status": "ok",
        },
        "compression": {
            "original_bytes": protected_bytes,
            "redundancy_bytes": redundancy_bytes,
            "space_saved_bytes": protected_bytes - redundancy_bytes,
            "ratio": round(protected_bytes / redundancy_bytes, 3) if redundancy_bytes else None,
            "status": "ok",
        },
        "unprotected": {
            "global_file_count": unprotected_file_count,
            "accessible_file_count": accessible_file_count,
            "preview": preview,
        },
    }

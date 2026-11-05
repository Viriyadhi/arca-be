import logging
import os
import subprocess
from contextlib import AbstractContextManager, ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast

import zstandard
from django.contrib.auth import get_user_model
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.http import FileResponse, JsonResponse
from django.views.decorators.http import require_GET

from files.services import get_file, get_file_path, get_user_storage_root
from storage.capacity import is_storage_full
from storage.services import recover_missing_file

from .service import list_file_versions, prepare_version_download

logger = logging.getLogger(__name__)


@require_GET
def file_versions_view(request, file_id):
    user = request.user

    if not user.is_authenticated:
        return JsonResponse(
            {"error": "Please sign in to view this file's history."},
            status=401,
        )

    try:
        stored_file = get_file(user, file_id)
        versions = list_file_versions(stored_file)
        version_items = []

        for position, version in enumerate(versions):
            version_items.append(
                {
                    "id": version.pk,
                    "version_number": version.version_number,
                    "previous_version_id": version.previous_version_id,
                    "size_bytes": version.size_bytes,
                    "sha256": version.sha256,
                    "created_at": version.created_at,
                    "is_current": position == 0,
                }
            )

    except PermissionDenied:
        return JsonResponse(
            {"error": "Your account cannot access this file."},
            status=403,
        )
    except ValidationError as error:
        return JsonResponse({"errors": error.messages}, status=404)
    except DatabaseError:
        logger.exception("Version history could not be loaded.")
        return JsonResponse(
            {"error": "Version history is temporarily unavailable."},
            status=503,
        )

    return JsonResponse(
        {
            "file": {"id": stored_file.pk, "name": stored_file.name},
            "version_count": len(version_items),
            "versions": version_items,
        }
    )


@require_GET
def file_version_download_view(request, file_id, version_id):
    user = request.user

    if not user.is_authenticated:
        return JsonResponse(
            {"error": "Please sign in to download this version."},
            status=401,
        )

    download_file = None
    download_name = ""

    try:
        with ExitStack() as cleanup:
            for attempt in range(2):
                try:
                    with cast(AbstractContextManager[None], transaction.atomic()):
                        try:
                            locked_owner = (
                                get_user_model()
                                ._default_manager.select_for_update()
                                .get(pk=user.pk)
                            )
                        except ObjectDoesNotExist:
                            raise PermissionDenied(
                                "The account is unavailable."
                            ) from None

                        stored_file = get_file(locked_owner, file_id)
                        versions = list(list_file_versions(stored_file))

                        if not any(version.pk == version_id for version in versions):
                            raise ValidationError(
                                {"version_id": "Version not found for this file."}
                            )

                        user_root = get_user_storage_root(locked_owner)
                        workspace = Path(
                            cleanup.enter_context(
                                TemporaryDirectory(
                                    dir=user_root, prefix=".arca-history-"
                                )
                            )
                        )
                        latest_path = workspace / "latest"
                        os.link(get_file_path(locked_owner, stored_file), latest_path)
                except FileNotFoundError:
                    if attempt == 1:
                        raise
                    try:
                        recover_missing_file(user, file_id)
                    except (FileExistsError, ValidationError):
                        # Reload after a concurrent recovery, rename or replacement.
                        pass
                else:
                    download_file = prepare_version_download(
                        stored_file,
                        version_id,
                        latest_path,
                        versions=versions,
                        working_directory=workspace,
                        download_directory=user_root,
                    )
                    download_name = cast(str, getattr(stored_file, "name", None))
                    break

            if download_file is None:
                raise OSError("The historical download could not be prepared.")

        response = FileResponse(
            download_file,
            as_attachment=True,
            filename=download_name,
        )
        download_file = None
        return response

    except PermissionDenied:
        return JsonResponse(
            {"error": "Your account cannot access this file."},
            status=403,
        )
    except ValidationError as error:
        fields = getattr(error, "error_dict", {})
        status_code = 404 if {"file_id", "version_id"}.intersection(fields) else 503
        return JsonResponse({"errors": error.messages}, status=status_code)
    except (
        DatabaseError,
        OSError,
        ValueError,
        subprocess.CalledProcessError,
        zstandard.ZstdError,
    ) as error:
        logger.exception("Historical download could not be prepared.")
        return JsonResponse(
            {"error": "This version could not be rebuilt and verified for download."},
            status=507 if is_storage_full(error) else 503,
        )
    finally:
        if download_file is not None:
            download_file.close()

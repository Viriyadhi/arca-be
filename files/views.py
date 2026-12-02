import json
import logging
import subprocess
from collections.abc import Iterable
from typing import cast

import zstandard
from django.contrib.auth.base_user import AbstractBaseUser
from django.core.exceptions import (
    ObjectDoesNotExist,
    PermissionDenied,
    SuspiciousOperation,
    ValidationError,
)
from django.db import DatabaseError
from django.http import FileResponse, HttpResponse, JsonResponse
from django.http.multipartparser import MultiPartParser, MultiPartParserError
from django.views.decorators.http import (
    require_GET,
    require_http_methods,
    require_POST,
)

from storage.capacity import is_storage_full
from storage.services import get_file_protection, protect_file

from .downloads import create_download_zip, open_file_for_download
from .models import File
from .responses import ResponsePaths
from .services import (
    create_folder,
    delete_file,
    delete_folder,
    get_file,
    get_file_details,
    get_folder,
    get_folder_breadcrumbs,
    list_files,
    list_folders,
    move_file,
    move_folder,
    rename_file,
    rename_folder,
    replace_file,
    restore_file,
    restore_folder,
    upload_file,
)

logger = logging.getLogger(__name__)


def _file_listing_items(
    files: Iterable[File],
    paths: ResponsePaths,
    *,
    protection_filter: str = "all",
) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for stored_file in files:
        current_version_id = cast(
            "int | None",
            getattr(stored_file, "current_version_id", None),
        )
        protection = get_file_protection(stored_file, current_version_id)

        if protection_filter == "unprotected" and protection["is_protected"]:
            continue

        items.append(
            {
                "id": stored_file.pk,
                "name": stored_file.name,
                "folder_id": stored_file.folder_id,
                "path": paths.file_path(stored_file),
                "size_bytes": stored_file.size_bytes,
                "created_at": stored_file.created_at,
                "updated_at": stored_file.updated_at,
                "protection": protection,
            }
        )
    return items


def _validation_error_response(
    error: ValidationError,
    status_code: int = 400,
) -> JsonResponse:
    for item in getattr(error, "error_list", []):
        if item.code in {"quota_exceeded", "quota_not_configured"}:
            return JsonResponse(
                {"code": item.code, "detail": item.messages[0]},
                status=400,
            )

    return JsonResponse({"errors": error.messages}, status=status_code)


@require_http_methods(["GET", "POST"])
def folders_view(request):
    user = request.user

    if not user.is_authenticated:
        return JsonResponse(
            {"error": "Please sign in to view your folders."}, status=401
        )

    if request.method == "POST":
        return create_folder_response(request)

    if "parent_id" in request.GET:
        return JsonResponse(
            {"error": "Use folder_id instead of parent_id to browse a folder."},
            status=400,
        )

    requested_folder = request.GET.get("folder_id")
    folder_id = None

    if requested_folder is not None:
        try:
            folder_id = int(requested_folder)

            if folder_id <= 0:
                raise ValueError
        except ValueError:
            return JsonResponse(
                {"error": "The folder ID must be a positive whole number."},
                status=400,
            )
    try:
        breadcrumbs = [
            {"id": None, "name": "Home"},
            *(get_folder_breadcrumbs(user, folder_id) if folder_id is not None else []),
        ]
        files = list_files(user, folder_id)
        folders = list_folders(user, folder_id)
        paths = ResponsePaths(user)
        folder_items = [
            {
                "id": folder.pk,
                "name": folder.name,
                "parent_id": folder.parent_id,
                "path": paths.folder_path(folder),
            }
            for folder in folders
        ]
        file_items = _file_listing_items(files, paths)
    except PermissionDenied:
        return JsonResponse(
            {"error": "Forbidden Access"},
            status=403,
        )

    except ValidationError as error:
        return JsonResponse({"errors": error.message_dict}, status=404)
    except (DatabaseError, ValueError):
        logger.exception("The folder contents could not be loaded.")
        return JsonResponse(
            {"error": "The folder contents are temporarily unavailable."}, status=503
        )
    return JsonResponse(
        {"breadcrumbs": breadcrumbs, "folders": folder_items, "files": file_items}
    )


@require_http_methods(["GET", "PATCH", "DELETE"])
def folder_detail_view(request, folder_id):
    user = request.user

    if not user.is_authenticated:
        return JsonResponse(
            {"error": "Please sign to view this folder."},
            status=401,
        )

    if request.method == "PATCH":
        return update_folder_response(request, folder_id)
    if request.method == "DELETE":
        return folder_action_response(request, folder_id, delete_folder, deleted=True)

    try:
        folder = get_folder(user, folder_id)
        breadcrumbs = get_folder_breadcrumbs(user, folder_id)
        folder_path = ResponsePaths(user).folder_path(folder)
    except PermissionDenied:
        return JsonResponse(
            {"error": "Forbidden access."},
            status=403,
        )
    except ValidationError as error:
        return JsonResponse(
            {"errors": error.message_dict},
            status=404,
        )

    except DatabaseError:
        logger.exception("Folder details could not be loaded.")
        return JsonResponse(
            {"error": "Folder details are temporarily unavailable."}, status=503
        )

    return JsonResponse(
        {
            "folder": {
                "id": folder.pk,
                "name": folder.name,
                "parent_id": folder.parent_id,
                "path": folder_path,
                "breadcrumbs": breadcrumbs,
            }
        }
    )


def folder_action_response(request, folder_id, action, *, deleted=False):
    try:
        folder = action(request.user, folder_id)
        if deleted:
            return HttpResponse(status=204)
        folder_path = ResponsePaths(request.user).folder_path(folder)
        breadcrumbs = get_folder_breadcrumbs(request.user, folder.pk)
    except PermissionDenied:
        return JsonResponse(
            {"error": "Your account cannot access this folder."}, status=403
        )
    except ValidationError as error:
        fields = getattr(error, "error_dict", {})
        return JsonResponse(
            {"errors": error.messages}, status=404 if "folder_id" in fields else 400
        )
    except FileNotFoundError:
        return JsonResponse(
            {"error": "The folder or destination is unavailable on storage."},
            status=404,
        )
    except (DatabaseError, OSError) as error:
        logger.exception("The folder operation could not complete on storage.")
        return JsonResponse(
            {"error": "The folder operation could not complete on storage."},
            status=507 if is_storage_full(error) else 503,
        )
    return JsonResponse(
        {
            "folder": {
                "id": folder.pk,
                "name": folder.name,
                "parent_id": folder.parent_id,
                "path": folder_path,
                "breadcrumbs": breadcrumbs,
            }
        }
    )


def update_folder_response(request, folder_id):
    try:
        changes = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Send the folder changes as valid JSON."}, status=400
        )
    if not isinstance(changes, dict) or set(changes) not in ({"name"}, {"parent_id"}):
        return JsonResponse(
            {"error": "Send either name to rename or parent_id to move."}, status=400
        )
    if "name" in changes:
        name = changes["name"]
        if not isinstance(name, str):
            return JsonResponse(
                {"error": "Enter the new folder name as text."}, status=400
            )
        return folder_action_response(
            request,
            folder_id,
            lambda owner, item_id: rename_folder(owner, item_id, name),
        )
    parent_id = changes["parent_id"]
    if parent_id is not None and (
        isinstance(parent_id, bool) or not isinstance(parent_id, int) or parent_id <= 0
    ):
        return JsonResponse(
            {
                "error": "Use a positive whole number for parent_id, or null for your storage root."
            },
            status=400,
        )
    return folder_action_response(
        request,
        folder_id,
        lambda owner, item_id: move_folder(owner, item_id, parent_id),
    )


@require_POST
def folder_restore_view(request, folder_id):
    if not request.user.is_authenticated:
        return JsonResponse(
            {"error": "Please sign in to restore this folder."}, status=401
        )
    return folder_action_response(request, folder_id, restore_folder)


@require_GET
def file_download_view(request, file_id):
    user = request.user

    if not user.is_authenticated:
        return JsonResponse(
            {"error": "Please sign in to download this file."},
            status=401,
        )

    file_contents = None

    try:
        file_path, file_contents = open_file_for_download(user, file_id)
        response = FileResponse(
            file_contents,
            as_attachment=True,
            filename=file_path.name,
        )
        file_contents = None
        return response

    except (PermissionDenied, ObjectDoesNotExist):
        return JsonResponse(
            {"error": "Your account cannot access this file."},
            status=403,
        )
    except ValidationError as error:
        fields = getattr(error, "error_dict", {})
        status_code = 404 if "file_id" in fields else 503
        return JsonResponse({"errors": error.messages}, status=status_code)
    except (DatabaseError, OSError, ValueError, zstandard.ZstdError) as error:
        logger.exception("File download or recovery could not complete.")
        return JsonResponse(
            {
                "error": "The file is unavailable and could not be prepared for download."
            },
            status=507 if is_storage_full(error) else 503,
        )
    finally:
        if file_contents is not None:
            file_contents.close()


def create_folder_response(request):
    try:
        folder_details = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Send the folder details as valid JSON."},
            status=400,
        )

    if not isinstance(folder_details, dict):
        return JsonResponse(
            {"error": "Send an object containing the folder name and parent ID."},
            status=400,
        )

    folder_name = folder_details.get("name")
    parent_id = folder_details.get("parent_id")

    if not isinstance(folder_name, str):
        return JsonResponse(
            {"error": "Enter a folder name as text."},
            status=400,
        )

    if parent_id is not None and (
        isinstance(parent_id, bool) or not isinstance(parent_id, int) or parent_id <= 0
    ):
        return JsonResponse(
            {"error": "The parent folder ID must be a positive whole number."},
            status=400,
        )

    try:
        parent_folder = None

        if parent_id is not None:
            parent_folder = get_folder(request.user, parent_id)

        folder = create_folder(
            owner=request.user,
            name=folder_name,
            parent=parent_folder,
        )
        folder_path = ResponsePaths(request.user).folder_path(folder)
    except PermissionDenied:
        return JsonResponse(
            {"error": "Your account cannot access storage."},
            status=403,
        )
    except ValidationError as error:
        return JsonResponse(
            {"errors": error.messages},
            status=400,
        )
    except (DatabaseError, OSError) as error:
        logger.exception("Folder could not be created on primary storage.")

        return JsonResponse(
            {"error": "The folder could not be created on storage."},
            status=507 if is_storage_full(error) else 503,
        )

    return JsonResponse(
        {
            "folder": {
                "id": folder.pk,
                "name": folder.name,
                "parent_id": folder.parent_id,
                "path": folder_path,
            }
        },
        status=201,
    )


def _protect_saved_file(owner, file_id) -> str | None:
    try:
        protect_file(owner, file_id)
    except Exception:
        logger.exception("Could not confirm the redundant copy for file %s.", file_id)
        return "The file was saved, but its redundant copy could not be confirmed."

    return None


def upload_file_response(request):
    try:
        uploaded_files = request.FILES.getlist("file")
    except (MultiPartParserError, SuspiciousOperation):
        return JsonResponse({"error": "The upload could not be read."}, status=400)
    except OSError as error:
        logger.exception("The incoming upload could not be prepared.")
        return JsonResponse(
            {"error": "The upload could not be prepared on storage."},
            status=507 if is_storage_full(error) else 503,
        )

    if len(uploaded_files) != 1:
        return JsonResponse(
            {"error": "Choose one file to upload."},
            status=400,
        )

    requested_folder = request.POST.get("folder_id")
    folder_id = None

    if requested_folder is not None:
        try:
            folder_id = int(requested_folder)

            if folder_id <= 0:
                raise ValueError
        except ValueError:
            return JsonResponse(
                {"error": "The folder ID must be a positive whole number."},
                status=400,
            )

    conflict_action = request.POST.get("conflict_action")

    if conflict_action not in (None, "keep_both"):
        return JsonResponse(
            {"error": "Use keep_both or leave out conflict_action."},
            status=400,
        )

    try:
        destination_folder = None

        if folder_id is not None:
            destination_folder = get_folder(
                request.user,
                folder_id,
            )

        stored_file = upload_file(
            owner=request.user,
            uploaded_file=uploaded_files[0],
            folder=destination_folder,
            keep_both=conflict_action == "keep_both",
        )
        file_path = ResponsePaths(request.user).file_path(stored_file)

    except PermissionDenied:
        return JsonResponse(
            {"error": "Your account cannot access storage."},
            status=403,
        )
    except ValidationError as error:
        return _validation_error_response(error)
    except (DatabaseError, OSError) as error:
        logger.exception("Upload could not be saved to primary storage.")

        return JsonResponse(
            {
                "error": "There is not enough free storage."
                if is_storage_full(error)
                else "The upload could not be confirmed. Refresh before retrying."
            },
            status=507 if is_storage_full(error) else 503,
        )

    protection_warning = _protect_saved_file(request.user, stored_file.pk)

    return JsonResponse(
        {
            "file": {
                "id": stored_file.pk,
                "name": stored_file.name,
                "folder_id": stored_file.folder_id,
                "path": file_path,
                "size_bytes": stored_file.size_bytes,
                "sha256": stored_file.sha256,
                "created_at": stored_file.created_at,
                "updated_at": stored_file.updated_at,
            },
            "warning": protection_warning,
        },
        status=201,
    )


@require_http_methods(["PUT"])
def file_content_view(request, file_id):
    user = request.user

    if not user.is_authenticated:
        return JsonResponse(
            {"error": "Please sign in to replace this file."},
            status=401,
        )

    if request.content_type != "multipart/form-data":
        return JsonResponse(
            {"error": "Send the replacement as multipart/form-data with a file field."},
            status=415,
        )

    parsed_files = None

    try:
        get_file(user, file_id)

        parser = MultiPartParser(
            request.META,
            request,
            request.upload_handlers,
            request.encoding,
        )
        _, parsed_files = parser.parse()
        replacements = parsed_files.getlist("file") or []

        if set(parsed_files) != {"file"} or len(replacements) != 1:
            return JsonResponse(
                {"error": "Choose exactly one replacement file in the file field."},
                status=400,
            )

        stored_file = replace_file(
            owner=user,
            file_id=file_id,
            uploaded_file=replacements[0],
        )
        file_path = ResponsePaths(user).file_path(stored_file)

    except PermissionDenied:
        return JsonResponse(
            {"error": "Your account cannot access this file."},
            status=403,
        )
    except (MultiPartParserError, SuspiciousOperation):
        return JsonResponse(
            {"error": "The replacement upload could not be read."},
            status=400,
        )
    except ValidationError as error:
        field_errors = getattr(error, "error_dict", {})
        status_code = 404 if "file_id" in field_errors else 400

        return _validation_error_response(error, status_code=status_code)
    except (
        DatabaseError,
        OSError,
        ValueError,
        subprocess.CalledProcessError,
        zstandard.ZstdError,
    ) as error:
        logger.exception("File replacement could not be confirmed.")

        return JsonResponse(
            {
                "error": "The replacement could not be confirmed. Refresh before retrying."
            },
            status=507 if is_storage_full(error) else 503,
        )
    finally:
        if parsed_files is not None:
            for _, file_list in parsed_files.lists():
                for uploaded_file in file_list:
                    uploaded_file.close()

    protection_warning = _protect_saved_file(request.user, stored_file.pk)

    return JsonResponse(
        {
            "file": {
                "id": stored_file.pk,
                "name": stored_file.name,
                "folder_id": stored_file.folder_id,
                "path": file_path,
                "size_bytes": stored_file.size_bytes,
                "sha256": stored_file.sha256,
                "created_at": stored_file.created_at,
                "updated_at": stored_file.updated_at,
            },
            "warning": protection_warning,
        },
        status=200,
    )


@require_http_methods(["GET", "POST"])
def files_view(request):
    user = request.user

    if not user.is_authenticated:
        return JsonResponse(
            {"error": "Please sign in to view your files."},
            status=401,
        )

    if request.method == "POST":
        return upload_file_response(request)

    protection_filter = request.GET.get("protection", "all")
    if protection_filter not in {"all", "unprotected"}:
        return JsonResponse(
            {"error": "Choose all or unprotected for the protection filter."},
            status=400,
        )

    search_text = request.GET.get("search", "")
    ordering = request.GET.get("ordering", "name")
    requested_folder = request.GET.get("folder_id")
    all_folders = request.GET.get("all_folders", "false")
    if all_folders not in {"true", "false"}:
        return JsonResponse({"error": "Use true or false for all_folders."}, status=400)
    if all_folders == "true" and (
        requested_folder is not None or protection_filter != "unprotected"
    ):
        return JsonResponse(
            {"error": "Use all_folders=true only with protection=unprotected and no folder_id."},
            status=400,
        )
    folder_id = None

    if requested_folder is not None:
        try:
            folder_id = int(requested_folder)
            if folder_id <= 0:
                raise ValueError
        except ValueError:
            return JsonResponse(
                {"error": "The folder ID must be a positive whole number."},
                status=400,
            )

    try:
        files = list_files(
            user,
            folder_id,
            search=search_text,
            ordering=ordering,
            all_folders=all_folders == "true",
        )
        paths = ResponsePaths(user)
        file_items = _file_listing_items(
            files, paths, protection_filter=protection_filter
        )

    except PermissionDenied:
        return JsonResponse(
            {"error": "Your account cannot access storage."},
            status=403,
        )
    except ValidationError as error:
        field_errors = error.message_dict
        status_code = 400 if "ordering" in field_errors else 404
        return JsonResponse({"errors": field_errors}, status=status_code)
    except (DatabaseError, ValueError):
        logger.exception("The file list could not be loaded.")
        return JsonResponse(
            {"error": "The file list is temporarily unavailable."},
            status=503,
        )

    return JsonResponse({"files": file_items})


@require_http_methods(["GET", "PATCH", "DELETE"])
def file_detail_view(request, file_id):
    user = request.user

    if not user.is_authenticated:
        return JsonResponse(
            {"error": "Please sign in to view this file."},
            status=401,
        )

    if request.method == "PATCH":
        return update_file_response(request, file_id)

    if request.method == "DELETE":
        return delete_file_response(request, file_id)

    try:
        stored_file, current_version = get_file_details(user, file_id)
        protection = get_file_protection(stored_file, current_version.pk)
        file_path = ResponsePaths(user).file_path(stored_file)
    except PermissionDenied:
        return JsonResponse(
            {"error": "Your account cannot access storage."},
            status=403,
        )
    except ValidationError as error:
        return JsonResponse(
            {"errors": error.message_dict},
            status=404,
        )
    except (DatabaseError, ValueError):
        logger.exception("File details could not be loaded.")
        return JsonResponse(
            {"error": "File details are temporarily unavailable."},
            status=503,
        )

    uploader = cast(AbstractBaseUser, getattr(stored_file, "owner", None))

    return JsonResponse(
        {
            "file": {
                "id": stored_file.pk,
                "name": stored_file.name,
                "folder_id": stored_file.folder_id,
                "path": file_path,
                "size_bytes": stored_file.size_bytes,
                "sha256": stored_file.sha256,
                "created_at": stored_file.created_at,
                "updated_at": stored_file.updated_at,
                "uploader": {
                    "id": stored_file.owner_id,
                    "username": uploader.get_username(),
                },
                "current_version": {
                    "id": current_version.pk,
                    "version_number": current_version.version_number,
                    "created_at": current_version.created_at,
                },
                "protection": protection,
            }
        }
    )


def update_file_response(request, file_id):
    try:
        file_changes = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Send the file changes as valid JSON."},
            status=400,
        )

    if not isinstance(file_changes, dict) or set(file_changes) not in (
        {"name"},
        {"folder_id"},
    ):
        return JsonResponse(
            {"error": "Send either name to rename or folder_id to move."},
            status=400,
        )

    new_name = file_changes.get("name")
    folder_id = file_changes.get("folder_id")

    if "name" in file_changes and not isinstance(new_name, str):
        return JsonResponse(
            {"error": "Enter the new filename as text."},
            status=400,
        )

    if folder_id is not None and (
        isinstance(folder_id, bool) or not isinstance(folder_id, int) or folder_id <= 0
    ):
        return JsonResponse(
            {
                "error": (
                    "Use a positive whole number for the folder ID, "
                    "or null to move to your storage root."
                )
            },
            status=400,
        )

    try:
        if isinstance(new_name, str):
            stored_file = rename_file(
                owner=request.user,
                file_id=file_id,
                new_name=new_name,
            )
        else:
            stored_file = move_file(
                owner=request.user,
                file_id=file_id,
                folder_id=folder_id,
            )
        file_path = ResponsePaths(request.user).file_path(stored_file)
    except PermissionDenied:
        return JsonResponse(
            {"error": "Your account cannot access this file."},
            status=403,
        )
    except ValidationError as error:
        field_errors = getattr(error, "error_dict", {})
        status_code = 404 if "file_id" in field_errors else 400

        return JsonResponse(
            {"errors": error.messages},
            status=status_code,
        )
    except FileNotFoundError:
        return JsonResponse(
            {"error": "The file or destination folder is unavailable on storage."},
            status=404,
        )
    except (DatabaseError, OSError) as error:
        logger.exception("File could not be updated on primary storage.")

        return JsonResponse(
            {"error": "The file could not be updated on storage."},
            status=507 if is_storage_full(error) else 503,
        )

    return JsonResponse(
        {
            "file": {
                "id": stored_file.pk,
                "name": stored_file.name,
                "folder_id": stored_file.folder_id,
                "path": file_path,
                "size_bytes": stored_file.size_bytes,
                "sha256": stored_file.sha256,
                "created_at": stored_file.created_at,
                "updated_at": stored_file.updated_at,
            }
        }
    )


def delete_file_response(request, file_id):
    try:
        delete_file(
            owner=request.user,
            file_id=file_id,
        )
    except PermissionDenied:
        return JsonResponse(
            {"error": "Your account cannot access this file."},
            status=403,
        )
    except ValidationError as error:
        field_errors = getattr(error, "error_dict", {})
        status_code = 404 if "file_id" in field_errors else 400

        return JsonResponse(
            {"errors": error.messages},
            status=status_code,
        )
    except FileNotFoundError:
        return JsonResponse(
            {"error": "The file is unavailable on storage."},
            status=404,
        )
    except (DatabaseError, OSError) as error:
        logger.exception("File could not be moved to deleted-file storage.")

        return JsonResponse(
            {"error": "The file could not be deleted from storage."},
            status=507 if is_storage_full(error) else 503,
        )

    return HttpResponse(status=204)


@require_POST
def file_restore_view(request, file_id):
    user = request.user

    if not user.is_authenticated:
        return JsonResponse(
            {"error": "Please sign in to recover this file."},
            status=401,
        )

    try:
        stored_file = restore_file(
            owner=user,
            file_id=file_id,
        )
        file_path = ResponsePaths(user).file_path(stored_file)
    except PermissionDenied:
        return JsonResponse(
            {"error": "Your account cannot access this file."},
            status=403,
        )
    except ValidationError as error:
        field_errors = getattr(error, "error_dict", {})
        status_code = 404 if "file_id" in field_errors else 400

        return JsonResponse(
            {"errors": error.messages},
            status=status_code,
        )
    except FileNotFoundError:
        return JsonResponse(
            {
                "error": (
                    "The retained file or original folder is unavailable on storage."
                )
            },
            status=404,
        )
    except (DatabaseError, OSError, ValueError) as error:
        logger.exception("File could not be recovered from deleted-file storage.")

        return JsonResponse(
            {"error": "The file could not be recovered from storage."},
            status=507 if is_storage_full(error) else 503,
        )

    return JsonResponse(
        {
            "file": {
                "id": stored_file.pk,
                "name": stored_file.name,
                "folder_id": stored_file.folder_id,
                "path": file_path,
                "size_bytes": stored_file.size_bytes,
                "sha256": stored_file.sha256,
                "created_at": stored_file.created_at,
                "updated_at": stored_file.updated_at,
            }
        }
    )


@require_POST
def selected_files_download_view(request):
    if not request.user.is_authenticated:
        return JsonResponse(
            {"error": "Please sign in to download your files."},
            status=401,
        )

    try:
        download_details = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Send the selected file IDs as valid JSON."},
            status=400,
        )

    if not isinstance(download_details, dict):
        return JsonResponse(
            {"error": "Send an object containing file_ids."},
            status=400,
        )

    file_ids = download_details.get("file_ids", [])
    folder_ids = download_details.get("folder_ids", [])

    if (
        not isinstance(file_ids, list)
        or not isinstance(folder_ids, list)
        or not (file_ids or folder_ids)
    ):
        return JsonResponse(
            {
                "error": "Choose at least one file or folder using file_ids or folder_ids arrays."
            },
            status=400,
        )

    if any(
        isinstance(file_id, bool) or not isinstance(file_id, int) or file_id <= 0
        for file_id in [*file_ids, *folder_ids]
    ):
        return JsonResponse(
            {"error": "Each file or folder ID must be a positive whole number."},
            status=400,
        )

    try:
        archive_file = create_download_zip(
            owner=request.user,
            file_ids=file_ids,
            folder_ids=folder_ids,
        )
    except PermissionDenied:
        return JsonResponse(
            {"error": "Your account cannot access storage."},
            status=403,
        )
    except ValidationError as error:
        field_errors = getattr(error, "error_dict", {})
        status_code = (
            404 if "file_id" in field_errors or "folder_id" in field_errors else 400
        )

        return JsonResponse(
            {"errors": error.messages},
            status=status_code,
        )
    except (DatabaseError, OSError, ValueError, zstandard.ZstdError) as error:
        logger.exception("The selected files could not be prepared for download.")

        return JsonResponse(
            {"error": "The download could not be prepared. Please try again later."},
            status=507 if is_storage_full(error) else 503,
        )

    return FileResponse(
        archive_file,
        as_attachment=True,
        filename="arca-files.zip",
        content_type="application/zip",
    )

import json
from multiprocessing import Value

from django.core.exceptions import PermissionDenied, ValidationError
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_http_methods

from .services import (
    create_folder,
    get_file,
    get_folder,
    get_folder_breadcrumbs,
    list_files,
    list_folders,
)


@require_http_methods(["GET", "POST"])
def folders_view(request):
    user = request.user

    if not user.is_authenticated:
        return JsonResponse(
            {"error": "Please sign in to view your folders."}, status=401
        )

    requested_parent = request.GET.get("parent_id")
    parent_id = None

    if request.method == "POST":
        return create_folder_response(request)

    if requested_parent is not None:
        try:
            parent_id = int(requested_parent)

            if parent_id <= 0:
                raise ValueError
        except ValueError:
            return JsonResponse(
                {"error": "Folder doesn't exist"},
                status=400,
            )
    try:
        folders = list_folders(user, parent_id)
    except PermissionDenied:
        return JsonResponse(
            {"error": "Forbidden Access"},
            status=403,
        )

    except ValidationError as error:
        return JsonResponse({"errors": error.message_dict}, status=404)

    folder_items = []

    for folder in folders:
        folder_items.append(
            {
                "id": folder.pk,
                "name": folder.name,
                "parent_id": folder.parent_id,
            }
        )
    return JsonResponse({"folders": folder_items})


@require_GET
def folder_detail_view(request, folder_id):
    user = request.user

    if not user.is_authenticated:
        return JsonResponse(
            {"error": "Please sign to view this folder."},
            status=401,
        )

    try:
        folder = get_folder(user, folder_id)
        breadcrumbs = get_folder_breadcrumbs(user, folder_id)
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

    return JsonResponse(
        {
            "folder": {
                "id": folder.pk,
                "name": folder.name,
                "parent_id": folder.parent_id,
                "breadcrumbs": breadcrumbs,
            }
        }
    )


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

    return JsonResponse(
        {
            "folder": {
                "id": folder.pk,
                "name": folder.name,
                "parent_id": folder.parent_id,
            }
        },
        status=201,
    )


@require_GET
def files_view(request):
    user = request.user

    if not user.is_authenticated:
        return JsonResponse(
            {"error": "Please sign in to view your files."},
            status=401,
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
        files = list_files(user, folder_id)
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

    file_items = []

    for stored_file in files:
        file_items.append(
            {
                "id": stored_file.pk,
                "name": stored_file.name,
                "folder_id": stored_file.folder_id,
                "size_bytes": stored_file.size_bytes,
                "created_at": stored_file.created_at,
                "updated_at": stored_file.updated_at,
            }
        )

    return JsonResponse({"files": file_items})


@require_GET
def file_detail_view(request, file_id):
    user = request.user

    if not user.is_authenticated:
        return JsonResponse(
            {"error": "Please sign in to view this file."},
            status=401,
        )

    try:
        stored_file = get_file(user, file_id)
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

    return JsonResponse(
        {
            "file": {
                "id": stored_file.pk,
                "name": stored_file.name,
                "folder_id": stored_file.folder_id,
                "size_bytes": stored_file.size_bytes,
                "sha256": stored_file.sha256,
                "created_at": stored_file.created_at,
                "updated_at": stored_file.updated_at,
            }
        }
    )

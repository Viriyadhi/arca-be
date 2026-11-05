import logging

from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware

from storage.capacity import is_storage_full

logger = logging.getLogger(__name__)


class FileUploadCsrfMiddleware(CsrfViewMiddleware):
    """Keep Django's CSRF checks; report disk errors while it parses an upload.

    For multipart POSTs Django reads form data before calling the view, so a
    full upload-temp disk cannot be handled by the view's exception handler.
    """

    def process_view(self, request, callback, callback_args, callback_kwargs):
        try:
            return super().process_view(
                request, callback, callback_args, callback_kwargs
            )
        except OSError as error:
            match = request.resolver_match
            if (
                request.method != "POST"
                or match is None
                or match.view_name != "files:file-list"
            ):
                raise
            logger.exception(
                "The incoming upload could not be prepared during CSRF validation."
            )
            return JsonResponse(
                {"error": "The upload could not be prepared on storage."},
                status=507 if is_storage_full(error) else 503,
            )

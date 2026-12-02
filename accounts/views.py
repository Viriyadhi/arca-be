from django.contrib.auth import login, logout
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from .limit import authenticate_with_limit


@api_view(["GET"])
@permission_classes([AllowAny])
@ensure_csrf_cookie
def csrf_view(request):
    return Response({"message": "CSRF cookie ready."})


@api_view(["POST"])
@permission_classes([AllowAny])
@csrf_protect
def login_view(request):
    details = request.data
    if not isinstance(details, dict):
        return Response(
            {"detail": "Send an object containing your username and password."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    username = details.get("username")
    password = details.get("password")
    if (
        not isinstance(username, str)
        or not username
        or not isinstance(password, str)
        or not password
    ):
        return Response(
            {"detail": "Enter your username and password as text."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    user, retry_after = authenticate_with_limit(request, username, password)
    if retry_after is not None:
        return Response(
            {"detail": "Too many failed login attempts. Try again later."},
            status=status.HTTP_429_TOO_MANY_REQUESTS,
            headers={"Retry-After": str(retry_after)},
        )

    if user is None:
        return Response(
            {"detail": "Invalid username or password"},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    login(request, user)

    return Response({"message": "Login successful"})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def logout_view(request):
    logout(request)

    return Response({"message": "Logout successful"})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me_view(request):
    user = request.user

    return Response(
        {
            "id": user.id,
            "username": user.username,
            "email": user.email,
        }
    )

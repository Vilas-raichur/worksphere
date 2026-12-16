
from django.contrib.auth import authenticate, login, logout
from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie, csrf_protect

from django.conf import settings
from django.utils import timezone

from .session_constants import SESSION_LAST_ACTIVITY_KEY

from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import UserProfile


@ensure_csrf_cookie
def csrf_cookie(request):
    return JsonResponse({"detail": "CSRF cookie set."})


class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @method_decorator(csrf_protect)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def post(self, request):
        username = request.data.get("username", "").strip()
        password = request.data.get("password", "")

        if not username or not password:
            return Response(
                {"detail": "Username and password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = authenticate(
            request,
            username=username,
            password=password,
        )

        if user is None:
            return Response(
                {"detail": "Invalid username or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        profile = UserProfile.objects.select_related(
            "organization"
        ).filter(user=user).first()

        if profile is None or not profile.organization.is_active:
            return Response(
                {"detail": "Account is not available."},
                status=status.HTTP_403_FORBIDDEN,
            )

        login(request, user)

        session_last_activity = timezone.now().timestamp()

        request.session[SESSION_LAST_ACTIVITY_KEY] = (
            session_last_activity
        )
        request.session.set_expiry(
            settings.WORKSPHERE_SESSION_IDLE_TIMEOUT
        )

        return Response({
            "detail": "Login successful.",
            "user": {
                "id": user.id,
                "username": user.username,
                "role": profile.role,
                "session_last_activity": session_last_activity,
                "organization": {
                    "id": profile.organization_id,
                    "name": profile.organization.name,
                    "code": profile.organization.code,
                },
            },
        })


class LogoutView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    @method_decorator(csrf_protect)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def post(self, request):
        logout(request)
        return Response({"detail": "Logout successful."})




class SessionActivityView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    @method_decorator(csrf_protect)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def post(self, request):
        session_last_activity = timezone.now().timestamp()

        request.session[SESSION_LAST_ACTIVITY_KEY] = (
            session_last_activity
        )
        request.session.set_expiry(
            settings.WORKSPHERE_SESSION_IDLE_TIMEOUT
        )

        return Response({
            "detail": "Session activity confirmed.",
            "session_last_activity": session_last_activity,
        })



class CurrentUserView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile = UserProfile.objects.select_related(
            "organization"
        ).filter(user=request.user).first()

        if profile is None or not profile.organization.is_active:
            return Response(
                {"detail": "Account is not available."},
                status=status.HTTP_403_FORBIDDEN,
            )

        employee = getattr(request.user, "employee_record", None)

        if employee and employee.organization_id != profile.organization_id:
            employee = None

        return Response({
            "id": request.user.id,
            "username": request.user.username,
            "session_last_activity": request.session.get(
                SESSION_LAST_ACTIVITY_KEY
            ),
            "employee_id": employee.employee_id if employee else None,
            "onboarding_reference": (
                employee.onboarding_reference if employee else None
            ),
            "role": profile.role,
            "organization": {
                "id": profile.organization_id,
                "name": profile.organization.name,
                "code": profile.organization.code,
            },
        })

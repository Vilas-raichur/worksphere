
from django.conf import settings
from django.http import JsonResponse
from django.utils import timezone

from .session_constants import SESSION_LAST_ACTIVITY_KEY


class SessionInactivityMiddleware:
    """
    Enforces WorkSphere's server-side session inactivity timeout.

    Ordinary requests do not renew the activity timestamp.
    Only the explicit session activity endpoint renews it.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            timeout = settings.WORKSPHERE_SESSION_IDLE_TIMEOUT
            now = timezone.now().timestamp()

            last_activity = request.session.get(
                SESSION_LAST_ACTIVITY_KEY
            )

            if last_activity is None:
                # Give existing authenticated sessions a fresh starting
                # point when this feature is first deployed.
                request.session[SESSION_LAST_ACTIVITY_KEY] = now
                request.session.set_expiry(timeout)

            else:
                try:
                    last_activity = float(last_activity)
                except (TypeError, ValueError):
                    last_activity = None

                if (
                    last_activity is None
                    or now - last_activity >= timeout
                ):
                    request.session.flush()

                    return JsonResponse(
                        {
                            "detail": (
                                "Your session expired due to inactivity. "
                                "Please sign in again."
                            ),
                            "code": "session_expired",
                        },
                        status=401,
                    )

        return self.get_response(request)

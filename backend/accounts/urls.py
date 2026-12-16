
from django.urls import path

from .views import (
    csrf_cookie,
    LoginView,
    LogoutView,
    SessionActivityView,
    CurrentUserView,
)

urlpatterns = [
    path("csrf/", csrf_cookie, name="accounts-csrf"),
    path("login/", LoginView.as_view(), name="accounts-login"),
    path("logout/", LogoutView.as_view(), name="accounts-logout"),
    path(
        "session-activity/",
        SessionActivityView.as_view(),
        name="accounts-session-activity",
    ),
    path("me/", CurrentUserView.as_view(), name="accounts-current-user"),
]

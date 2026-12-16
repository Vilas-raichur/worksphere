
from django.utils import timezone

from .session_constants import SESSION_LAST_ACTIVITY_KEY

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from .models import Organization, UserProfile


class AccountsAuthenticationTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

        self.organization = Organization.objects.create(
            name="Authentication Test Organization",
            code="AUTHTEST",
        )

        self.user = self.create_user_with_profile(
            username="auth_test_admin",
            role=UserProfile.Role.SUPER_ADMIN,
        )

        self.login_url = reverse("accounts-login")
        self.logout_url = reverse("accounts-logout")
        self.current_user_url = reverse("accounts-current-user")
        self.session_activity_url = reverse(
            "accounts-session-activity"
        )
        self.csrf_url = reverse("accounts-csrf")

    def create_user_with_profile(self, username, role):
        user_model = get_user_model()

        user = user_model.objects.create_user(
            username=username,
            password="TestPassword123!",
        )

        UserProfile.objects.create(
            user=user,
            organization=self.organization,
            role=role,
        )

        return user

    def get_csrf_token(self):
        response = self.client.get(self.csrf_url)

        self.assertEqual(response.status_code, 200)
        self.assertIn(settings.CSRF_COOKIE_NAME, self.client.cookies)

        return self.client.cookies[settings.CSRF_COOKIE_NAME].value

    def login_with_csrf(self, username, password):
        csrf_token = self.get_csrf_token()

        return self.client.post(
            self.login_url,
            data={
                "username": username,
                "password": password,
            },
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

    def test_csrf_endpoint_sets_cookie(self):
        response = self.client.get(self.csrf_url)

        self.assertEqual(response.status_code, 200)
        self.assertIn(settings.CSRF_COOKIE_NAME, response.cookies)

    def test_login_requires_csrf_token(self):
        response = self.client.post(
            self.login_url,
            data={
                "username": "auth_test_admin",
                "password": "TestPassword123!",
            },
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)

    def test_successful_login_creates_session(self):
        response = self.login_with_csrf(
            "auth_test_admin",
            "TestPassword123!",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["detail"], "Login successful.")
        self.assertEqual(
            response.json()["user"]["role"],
            UserProfile.Role.SUPER_ADMIN,
        )
        self.assertEqual(
            response.json()["user"]["organization"]["code"],
            "AUTHTEST",
        )
        self.assertIsInstance(
            response.json()["user"]["session_last_activity"],
            (int, float),
        )
        self.assertIn("_auth_user_id", self.client.session)

    def test_invalid_credentials_are_rejected(self):
        response = self.login_with_csrf(
            "auth_test_admin",
            "WrongPassword123!",
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json()["detail"],
            "Invalid username or password.",
        )

    def test_login_rejects_inactive_organization(self):
        self.organization.is_active = False
        self.organization.save(update_fields=["is_active"])

        response = self.login_with_csrf(
            "auth_test_admin",
            "TestPassword123!",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json()["detail"],
            "Account is not available.",
        )
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_current_user_returns_authenticated_user(self):
        login_response = self.login_with_csrf(
            "auth_test_admin",
            "TestPassword123!",
        )
        self.assertEqual(login_response.status_code, 200)

        response = self.client.get(self.current_user_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["username"], "auth_test_admin")
        self.assertIsInstance(
            response.json()["session_last_activity"],
            (int, float),
        )
        self.assertEqual(
            response.json()["role"],
            UserProfile.Role.SUPER_ADMIN,
        )
        self.assertEqual(
            response.json()["organization"]["id"],
            self.organization.id,
        )

    def test_current_user_rejects_unauthenticated_request(self):
        response = self.client.get(self.current_user_url)

        self.assertEqual(response.status_code, 403)


    def test_expired_session_is_rejected(self):
        login_response = self.login_with_csrf(
            "auth_test_admin",
            "TestPassword123!",
        )
        self.assertEqual(login_response.status_code, 200)

        session = self.client.session
        session[SESSION_LAST_ACTIVITY_KEY] = (
            timezone.now().timestamp()
            - settings.WORKSPHERE_SESSION_IDLE_TIMEOUT
            - 1
        )
        session.save()

        response = self.client.get(self.current_user_url)

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json()["code"],
            "session_expired",
        )
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_normal_request_does_not_renew_inactivity(self):
        login_response = self.login_with_csrf(
            "auth_test_admin",
            "TestPassword123!",
        )
        self.assertEqual(login_response.status_code, 200)

        session = self.client.session
        previous_activity = (
            timezone.now().timestamp() - 600
        )
        session[SESSION_LAST_ACTIVITY_KEY] = previous_activity
        session.save()

        response = self.client.get(self.current_user_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.client.session[SESSION_LAST_ACTIVITY_KEY],
            previous_activity,
        )

    def test_session_activity_endpoint_renews_session(self):
        login_response = self.login_with_csrf(
            "auth_test_admin",
            "TestPassword123!",
        )
        self.assertEqual(login_response.status_code, 200)

        session = self.client.session
        previous_activity = (
            timezone.now().timestamp() - 600
        )
        session[SESSION_LAST_ACTIVITY_KEY] = previous_activity
        session.save()

        csrf_token = self.get_csrf_token()

        response = self.client.post(
            self.session_activity_url,
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["detail"],
            "Session activity confirmed.",
        )
        self.assertIsInstance(
            response.json()["session_last_activity"],
            (int, float),
        )

        updated_session = self.client.session

        self.assertGreater(
            updated_session[SESSION_LAST_ACTIVITY_KEY],
            previous_activity,
        )
        self.assertGreater(
            updated_session.get_expiry_age(),
            0,
        )

    def test_existing_session_without_activity_timestamp_is_initialized(self):
        login_response = self.login_with_csrf(
            "auth_test_admin",
            "TestPassword123!",
        )
        self.assertEqual(login_response.status_code, 200)

        session = self.client.session
        session.pop(SESSION_LAST_ACTIVITY_KEY, None)
        session.save()

        response = self.client.get(self.current_user_url)

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            SESSION_LAST_ACTIVITY_KEY,
            self.client.session,
        )


    def test_logout_ends_session(self):
        login_response = self.login_with_csrf(
            "auth_test_admin",
            "TestPassword123!",
        )
        self.assertEqual(login_response.status_code, 200)
        self.assertIn("_auth_user_id", self.client.session)

        csrf_token = self.get_csrf_token()

        logout_response = self.client.post(
            self.logout_url,
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(logout_response.status_code, 200)
        self.assertEqual(
            logout_response.json()["detail"],
            "Logout successful.",
        )
        self.assertNotIn("_auth_user_id", self.client.session)

        current_user_response = self.client.get(self.current_user_url)
        self.assertEqual(current_user_response.status_code, 403)

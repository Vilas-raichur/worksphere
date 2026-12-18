from datetime import timedelta

import threading

from django.db import close_old_connections
from django.test import TransactionTestCase

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.test import TestCase, override_settings

from rest_framework.test import APIRequestFactory

from django.utils import timezone
from unittest.mock import patch

from accounts.models import Organization
from employees.models import (
    Branch,
    Department,
    Designation,
    Employee,
    EmployeeActivationOTP,
    EmployeeActivationToken,
)
from employees.services import (
    ACTIVATION_OTP_MAX_ATTEMPTS,
    activate_employee_account,
    create_employee_activation_otp,
    hash_activation_token,
    set_employee_activation_password,
    verify_employee_activation_otp,
)

from employees.views import RequestEmployeeActivationOTPAPIView


User = get_user_model()


class EmployeeActivationOTPTests(TestCase):

    def setUp(self):
        self.organization = Organization.objects.create(
            name="Activation Test Organization",
            code="ACTTEST",
        )

        self.department = Department.objects.create(
            organization=self.organization,
            name="Activation Test Department",
            code="ACTDEPT",
        )

        self.designation = Designation.objects.create(
            organization=self.organization,
            name="Activation Test Designation",
            code="ACTDES",
        )

        self.branch = Branch.objects.create(
            organization=self.organization,
            name="Activation Test Branch",
            code="ACTBR",
            state="Karnataka",
            city="Mysuru",
        )

        self.user = User.objects.create_user(
            username="activation_test_employee",
            password="Temporary-Password-123!",
            is_active=False,
        )

        self.employee = Employee.objects.create(
            organization=self.organization,
            user=self.user,
            onboarding_reference="ACT-000001",
            first_name="Activation",
            last_name="Employee",
            official_email="activation.employee@example.com",
            registered_mobile="9876543210",
            joining_date=timezone.localdate(),
            employee_type="FULL_TIME",
            department=self.department,
            designation=self.designation,
            branch=self.branch,
            status=Employee.Status.PENDING_ONBOARDING,
        )

        self.raw_token = "activation-test-raw-token"

        self.activation_token = (
            EmployeeActivationToken.objects.create(
                employee=self.employee,
                token_hash=hash_activation_token(
                    self.raw_token
                ),
                expires_at=(
                    timezone.now() + timedelta(hours=24)
                ),
            )
        )

        self.otp_code = "123456"

    def create_otp(
        self,
        code=None,
        expires_at=None,
        verified_at=None,
        attempts=0,
    ):
        return EmployeeActivationOTP.objects.create(
            activation_token=self.activation_token,
            channel=EmployeeActivationOTP.Channel.EMAIL,
            code_hash=make_password(
                code or self.otp_code
            ),
            expires_at=(
                expires_at
                or timezone.now() + timedelta(minutes=10)
            ),
            verified_at=verified_at,
            attempts=attempts,
        )

    def verify(self, code):
        return verify_employee_activation_otp(
            raw_token=self.raw_token,
            onboarding_reference=self.employee.onboarding_reference,
            otp_code=code,
        )

    def test_correct_otp_is_verified(self):
        otp = self.create_otp()

        result = self.verify(self.otp_code)

        otp.refresh_from_db()

        self.assertEqual(result.pk, otp.pk)
        self.assertIsNotNone(otp.verified_at)
        self.assertEqual(otp.attempts, 1)
        self.assertIsNone(otp.invalidated_at)

    def test_wrong_attempt_is_persisted(self):
        otp = self.create_otp()

        with self.assertRaisesMessage(ValueError, "Invalid OTP."):
            self.verify("000000")

        otp.refresh_from_db()

        self.assertEqual(otp.attempts, 1)
        self.assertIsNone(otp.invalidated_at)

    def test_maximum_attempts_persist_and_invalidate_otp(self):
        otp = self.create_otp()

        for attempt in range(ACTIVATION_OTP_MAX_ATTEMPTS):
            with self.assertRaises(ValueError):
                self.verify("000000")

            otp.refresh_from_db()

            self.assertEqual(otp.attempts, attempt + 1)

        self.assertIsNotNone(otp.invalidated_at)

        attempts_after_invalidation = otp.attempts

        with self.assertRaises(ValueError):
            self.verify(self.otp_code)

        otp.refresh_from_db()

        self.assertEqual(
            otp.attempts,
            attempts_after_invalidation,
        )

    def test_expired_unverified_otp_is_persistently_invalidated(self):
        otp = self.create_otp(
            expires_at=timezone.now() - timedelta(minutes=1)
        )

        with self.assertRaisesMessage(ValueError, "OTP has expired."):
            self.verify(self.otp_code)

        otp.refresh_from_db()

        self.assertIsNotNone(otp.invalidated_at)
        self.assertEqual(otp.attempts, 0)


    def test_activation_rejects_unverified_otp(self):
        self.create_otp()

        with self.assertRaisesMessage(
            ValueError,
            "Activation OTP must be verified before creating a password.",
        ):
            activate_employee_account(
                raw_token=self.raw_token,
                onboarding_reference=self.employee.onboarding_reference,
            )

        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)

    def test_activation_rejects_expired_verified_otp(self):
        otp = self.create_otp(
            expires_at=timezone.now() - timedelta(minutes=1),
            verified_at=timezone.now() - timedelta(minutes=2),
        )

        with self.assertRaisesMessage(
            ValueError,
            "Activation OTP has expired. Request a new OTP.",
        ):
            activate_employee_account(
                raw_token=self.raw_token,
                onboarding_reference=self.employee.onboarding_reference,
            )

        otp.refresh_from_db()
        self.user.refresh_from_db()

        self.assertIsNotNone(otp.invalidated_at)
        self.assertFalse(self.user.is_active)

    def test_activation_rejects_already_active_account(self):
        self.create_otp(
            verified_at=timezone.now(),
        )

        self.user.is_active = True
        self.user.save(update_fields=["is_active"])

        with self.assertRaisesMessage(
            ValueError,
            "Activation token is invalid or expired.",
        ):
            activate_employee_account(
                raw_token=self.raw_token,
                onboarding_reference=self.employee.onboarding_reference,
            )


    def test_verified_but_expired_otp_cannot_set_password(self):
        otp = self.create_otp(
            expires_at=timezone.now() - timedelta(minutes=1),
            verified_at=timezone.now() - timedelta(minutes=2),
        )

        with self.assertRaisesMessage(
            ValueError,
            "Activation OTP has expired.",
        ):
            set_employee_activation_password(
                raw_token=self.raw_token,
                onboarding_reference=self.employee.onboarding_reference,
                password="New-Strong-Password-123!",
            )

        self.user.refresh_from_db()
        self.activation_token.refresh_from_db()
        otp.refresh_from_db()

        self.assertFalse(self.user.is_active)
        self.assertIsNone(self.activation_token.used_at)
        self.assertIsNotNone(otp.invalidated_at)

    @patch(
        "employees.services.send_employee_activation_otp_notification"
    )
    def test_resending_otp_invalidates_previous_verified_otp(
        self,
        mock_notification,
    ):
        old_verified_otp = self.create_otp(
            verified_at=timezone.now()
        )

        old_unverified_otp = self.create_otp(
            code="654321"
        )

        new_otp = create_employee_activation_otp(
            raw_token=self.raw_token,
            onboarding_reference=self.employee.onboarding_reference,
        )

        old_verified_otp.refresh_from_db()
        old_unverified_otp.refresh_from_db()

        self.assertIsNotNone(old_verified_otp.invalidated_at)
        self.assertIsNotNone(old_unverified_otp.invalidated_at)
        self.assertIsNone(new_otp.invalidated_at)

    @patch(
        "employees.services.send_employee_activation_otp_notification"
    )
    def test_successful_activation_consumes_token_and_otp(
        self,
        mock_notification,
    ):
        otp = self.create_otp(
            verified_at=timezone.now()
        )

        employee = set_employee_activation_password(
            raw_token=self.raw_token,
            onboarding_reference=self.employee.onboarding_reference,
            password="New-Strong-Password-123!",
        )

        self.user.refresh_from_db()
        self.activation_token.refresh_from_db()
        otp.refresh_from_db()

        self.assertEqual(employee.pk, self.employee.pk)
        self.assertTrue(self.user.is_active)
        self.assertTrue(
            check_password(
                "New-Strong-Password-123!",
                self.user.password,
            )
        )
        self.assertIsNotNone(self.activation_token.used_at)
        self.assertIsNotNone(otp.invalidated_at)

    def test_otp_code_is_stored_as_a_hash(self):
        otp = self.create_otp()

        self.assertNotEqual(otp.code_hash, self.otp_code)
        self.assertTrue(
            check_password(self.otp_code, otp.code_hash)
        )

    def test_wrong_onboarding_reference_is_rejected(self):
        self.create_otp()

        with self.assertRaisesMessage(
            ValueError,
            "Activation token and onboarding reference do not match.",
        ):
            verify_employee_activation_otp(
                raw_token=self.raw_token,
                onboarding_reference="WRONG-REFERENCE",
                otp_code=self.otp_code,
            )
    def test_used_activation_token_cannot_be_reused(self):
        self.create_otp(
            verified_at=timezone.now()
        )

        set_employee_activation_password(
            raw_token=self.raw_token,
            onboarding_reference=self.employee.onboarding_reference,
            password="New-Strong-Password-123!",
        )

        with self.assertRaisesMessage(
            ValueError,
            "Activation token is invalid or expired.",
        ):
            set_employee_activation_password(
                raw_token=self.raw_token,
                onboarding_reference=self.employee.onboarding_reference,
                password="Another-Strong-Password-123!",
            )



class EmployeeActivationOTPConcurrencyTests(TransactionTestCase):

    reset_sequences = True

    def setUp(self):
        self.organization = Organization.objects.create(
            name="OTP Concurrency Organization",
            code="OTPCON",
        )

        self.department = Department.objects.create(
            organization=self.organization,
            name="OTP Concurrency Department",
            code="OTPCONDEPT",
        )

        self.designation = Designation.objects.create(
            organization=self.organization,
            name="OTP Concurrency Designation",
            code="OTPCONDES",
        )

        self.branch = Branch.objects.create(
            organization=self.organization,
            name="OTP Concurrency Branch",
            code="OTPCONBR",
            state="Karnataka",
            city="Mysuru",
        )

        self.user = User.objects.create_user(
            username="otp_concurrency_employee",
            password="Temporary-Password-123!",
            is_active=False,
        )

        self.employee = Employee.objects.create(
            organization=self.organization,
            user=self.user,
            onboarding_reference="OTPCON-000001",
            first_name="Concurrency",
            last_name="Employee",
            official_email="otp.concurrency@example.com",
            registered_mobile="9876543210",
            joining_date=timezone.localdate(),
            employee_type="FULL_TIME",
            department=self.department,
            designation=self.designation,
            branch=self.branch,
            status=Employee.Status.PENDING_ONBOARDING,
        )

        self.raw_token = "otp-concurrency-test-token"

        self.activation_token = (
            EmployeeActivationToken.objects.create(
                employee=self.employee,
                token_hash=hash_activation_token(
                    self.raw_token
                ),
                expires_at=timezone.now() + timedelta(hours=24),
            )
        )

        self.otp = EmployeeActivationOTP.objects.create(
            activation_token=self.activation_token,
            channel=EmployeeActivationOTP.Channel.EMAIL,
            code_hash=make_password("123456"),
            expires_at=timezone.now() + timedelta(minutes=10),
        )

    def test_concurrent_wrong_attempts_cannot_exceed_maximum(self):
        worker_count = ACTIVATION_OTP_MAX_ATTEMPTS + 1
        barrier = threading.Barrier(worker_count)

        results = []
        results_lock = threading.Lock()

        def worker():
            close_old_connections()

            try:
                barrier.wait(timeout=15)

                try:
                    verify_employee_activation_otp(
                        raw_token=self.raw_token,
                        onboarding_reference=(
                            self.employee.onboarding_reference
                        ),
                        otp_code="000000",
                    )
                    result = "unexpected_success"

                except ValueError:
                    result = "rejected"

                with results_lock:
                    results.append(result)

            except Exception as exc:
                with results_lock:
                    results.append(
                        f"unexpected_error: {exc!r}"
                    )

            finally:
                close_old_connections()

        threads = [
            threading.Thread(target=worker)
            for _ in range(worker_count)
        ]

        for thread in threads:
            thread.start()

        for thread in threads:
            thread.join(timeout=30)

        self.assertTrue(
            all(not thread.is_alive() for thread in threads),
            "A concurrent OTP verification thread did not finish.",
        )

        self.assertEqual(len(results), worker_count)

        unexpected_results = [
            result
            for result in results
            if result != "rejected"
        ]

        self.assertEqual(unexpected_results, [])

        self.otp.refresh_from_db()

        self.assertEqual(
            self.otp.attempts,
            ACTIVATION_OTP_MAX_ATTEMPTS,
        )
        self.assertIsNotNone(self.otp.invalidated_at)


@override_settings(
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "worksphere-activation-throttle-tests",
        }
    }
)
class EmployeeActivationThrottleTests(TestCase):

    def test_otp_request_endpoint_returns_429_after_rate_limit(self):
        factory = APIRequestFactory()

        activation_view = (
            RequestEmployeeActivationOTPAPIView.as_view()
        )

        responses = []

        for attempt in range(6):
            request = factory.post(
                "/api/employees/activation/otp/request/",
                {},
                format="json",
                REMOTE_ADDR="203.0.113.42",
            )

            response = activation_view(request)
            responses.append(response.status_code)

        self.assertEqual(
            responses[:5],
            [400, 400, 400, 400, 400],
        )

        self.assertEqual(
            responses[5],
            429,
            "The sixth OTP request should be rate limited.",
        )

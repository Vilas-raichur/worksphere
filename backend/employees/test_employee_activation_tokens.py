
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from accounts.models import Organization
from employees.models import (
    Branch,
    Department,
    Designation,
    Employee,
    EmployeeActivationToken,
)
from employees.services import (
    create_employee_activation_token,
    get_valid_employee_activation_token,
    hash_activation_token,
    resend_employee_activation_notification,
)


User = get_user_model()


class EmployeeActivationTokenTests(TestCase):

    def setUp(self):
        self.organization = Organization.objects.create(
            name="Activation Token Test Organization",
            code="ACTTOKEN",
            activation_link_expiry_hours=24,
        )

        self.department = Department.objects.create(
            organization=self.organization,
            name="Activation Token Department",
            code="ACTTOKENDEPT",
        )

        self.designation = Designation.objects.create(
            organization=self.organization,
            name="Activation Token Designation",
            code="ACTTOKENDES",
        )

        self.branch = Branch.objects.create(
            organization=self.organization,
            name="Activation Token Branch",
            code="ACTTOKENBR",
            state="Karnataka",
            city="Mysuru",
        )

        self.user = User.objects.create_user(
            username="activation_token_employee",
            password="Temporary-Password-123!",
            is_active=False,
        )

        self.employee = Employee.objects.create(
            organization=self.organization,
            user=self.user,
            onboarding_reference="ACTTOKEN-000001",
            first_name="Activation",
            last_name="Token",
            official_email="activation.token@example.com",
            registered_mobile="9876543210",
            joining_date=timezone.localdate(),
            employee_type="FULL_TIME",
            department=self.department,
            designation=self.designation,
            branch=self.branch,
            status=Employee.Status.PENDING_ONBOARDING,
        )

    def create_existing_token(self, raw_token):
        return EmployeeActivationToken.objects.create(
            employee=self.employee,
            token_hash=hash_activation_token(raw_token),
            expires_at=timezone.now() + timedelta(hours=24),
        )

    def test_token_is_stored_as_hash_and_raw_token_is_returned(self):
        raw_token, activation_token = (
            create_employee_activation_token(self.employee)
        )

        activation_token.refresh_from_db()

        self.assertTrue(raw_token)
        self.assertNotEqual(
            activation_token.token_hash,
            raw_token,
        )
        self.assertEqual(
            activation_token.token_hash,
            hash_activation_token(raw_token),
        )

    def test_token_expiry_uses_organization_configuration(self):
        _, activation_token = create_employee_activation_token(
            self.employee
        )

        expected_seconds = (
            self.organization.activation_link_expiry_hours * 3600
        )

        actual_seconds = (
            activation_token.expires_at
            - activation_token.created_at
        ).total_seconds()

        self.assertAlmostEqual(
            actual_seconds,
            expected_seconds,
            delta=2,
        )

    def test_creating_new_token_invalidates_previous_unused_token(self):
        previous_token = self.create_existing_token(
            "previous-activation-token"
        )

        _, new_token = create_employee_activation_token(
            self.employee
        )

        previous_token.refresh_from_db()

        self.assertIsNotNone(previous_token.invalidated_at)
        self.assertIsNone(new_token.invalidated_at)
        self.assertIsNone(new_token.used_at)

    def test_expired_activation_token_is_rejected(self):
        raw_token, activation_token = (
            create_employee_activation_token(self.employee)
        )

        activation_token.expires_at = (
            timezone.now() - timedelta(minutes=1)
        )
        activation_token.save(update_fields=["expires_at"])

        with self.assertRaisesMessage(
            ValueError,
            "Activation token is invalid or expired.",
        ):
            get_valid_employee_activation_token(raw_token)

    def test_invalidated_activation_token_is_rejected(self):
        raw_token, activation_token = (
            create_employee_activation_token(self.employee)
        )

        activation_token.invalidated_at = timezone.now()
        activation_token.save(update_fields=["invalidated_at"])

        with self.assertRaisesMessage(
            ValueError,
            "Activation token is invalid or expired.",
        ):
            get_valid_employee_activation_token(raw_token)

    def test_active_employee_cannot_receive_activation_token(self):
        self.user.is_active = True
        self.user.save(update_fields=["is_active"])

        with self.assertRaisesMessage(
            ValueError,
            "Employee account is already active.",
        ):
            create_employee_activation_token(self.employee)

        self.assertFalse(
            EmployeeActivationToken.objects.filter(
                employee=self.employee
            ).exists()
        )

    def test_non_pending_employee_cannot_receive_activation_token(self):
        self.employee.status = Employee.Status.ACTIVE
        self.employee.save(update_fields=["status"])

        with self.assertRaisesMessage(
            ValueError,
            "Activation token can only be created before onboarding activation.",
        ):
            create_employee_activation_token(self.employee)

        self.assertFalse(
            EmployeeActivationToken.objects.filter(
                employee=self.employee
            ).exists()
        )

    @patch("employees.services.can_manage_employee_activation")
    def test_unauthorized_user_cannot_resend_activation_link(
        self,
        mock_permission,
    ):
        mock_permission.return_value = False

        with self.assertRaisesMessage(
            PermissionError,
            "Only the assigned HR user or an Admin in the same organization may resend an employee activation link.",
        ):
            resend_employee_activation_notification(
                employee=self.employee,
                requested_by=self.user,
            )

        mock_permission.assert_called_once_with(
            self.employee,
            self.user,
        )

        self.assertFalse(
            EmployeeActivationToken.objects.filter(
                employee=self.employee
            ).exists()
        )

    @patch("employees.services.send_employee_activation_notification")
    @patch("employees.services.can_manage_employee_activation")
    def test_authorized_resend_creates_token_and_sends_notification(
        self,
        mock_permission,
        mock_notification,
    ):
        mock_permission.return_value = True

        previous_token = self.create_existing_token(
            "previous-resend-token"
        )

        with self.captureOnCommitCallbacks(execute=True):
            new_token = resend_employee_activation_notification(
                employee=self.employee,
                requested_by=self.user,
            )

        previous_token.refresh_from_db()

        self.assertIsNotNone(previous_token.invalidated_at)
        self.assertIsNone(new_token.invalidated_at)
        self.assertEqual(new_token.employee_id, self.employee.pk)

        mock_permission.assert_called_once_with(
            self.employee,
            self.user,
        )

        mock_notification.assert_called_once()

        notification_kwargs = mock_notification.call_args.kwargs

        self.assertEqual(
            notification_kwargs["employee"].pk,
            self.employee.pk,
        )
        self.assertTrue(notification_kwargs["raw_token"])
        self.assertEqual(
            new_token.token_hash,
            hash_activation_token(
                notification_kwargs["raw_token"]
            ),
        )

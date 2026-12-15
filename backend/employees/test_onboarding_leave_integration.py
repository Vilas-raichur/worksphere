
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from accounts.models import (
    DocumentRequirement,
    Organization,
    UserProfile,
)
from employees.models import (
    Branch,
    Department,
    DepartmentApprover,
    Designation,
    Employee,
    EmployeeDocument,
    EmployeeEligibilityHistory,
    EmployeeIDConfiguration,
)
from employees.services import (
    approve_employee_onboarding,
    create_employee,
    verify_employee_document,
)
from leave_management.accrual_services import accrue_monthly_leave
from leave_management.models import (
    LeaveBalance,
    LeaveBalanceTransaction,
    LeavePolicy,
    LeavePolicyRule,
    LeavePolicyVersion,
    LeaveType,
)


User = get_user_model()


class OnboardingLeaveIntegrationTests(TestCase):

    def setUp(self):
        # ---------------------------------------------------------
        # 1. Organization and organizational structure
        # ---------------------------------------------------------
        self.organization = Organization.objects.create(
            name="Onboarding Integration Organization",
            code="ONBINT",
        )

        self.department = Department.objects.create(
            organization=self.organization,
            name="Integration Department",
            code="ONBINTDEPT",
        )

        self.designation = Designation.objects.create(
            organization=self.organization,
            name="Integration Developer",
            code="ONBINTDES",
        )

        self.branch = Branch.objects.create(
            organization=self.organization,
            name="Integration Branch",
            code="ONBINTBR",
            state="Karnataka",
            city="Mysuru",
        )

        # ---------------------------------------------------------
        # 2. Super Admin: publishes the leave policy
        # ---------------------------------------------------------
        publisher_user = User.objects.create_user(
            username="onboarding_policy_publisher",
            password="TestOnlyPassword123!",
        )

        self.publisher = UserProfile.objects.create(
            user=publisher_user,
            organization=self.organization,
            role=UserProfile.Role.SUPER_ADMIN,
        )

        # ---------------------------------------------------------
        # 3. HR: creates employees and verifies documents
        # ---------------------------------------------------------
        self.hr_user = User.objects.create_user(
            username="onboarding_integration_hr",
            email="onboarding.hr@example.com",
            password="TestOnlyPassword123!",
        )

        UserProfile.objects.create(
            user=self.hr_user,
            organization=self.organization,
            role=UserProfile.Role.HR,
        )

        # Allow this HR user to verify documents
        # for employees in the test department.
        DepartmentApprover.objects.create(
            organization=self.organization,
            department=self.department,
            hr_user=self.hr_user,
            is_active=True,
        )

        # ---------------------------------------------------------
        # 4. Required onboarding document
        # ---------------------------------------------------------
        self.document_requirement = DocumentRequirement.objects.create(
            organization=self.organization,
            code="INTEGRATION_ID",
            name="Integration Identity Document",
            is_required=True,
            is_active=True,
        )

        # ---------------------------------------------------------
        # 5. Employee ID configuration
        # ---------------------------------------------------------
        self.id_configuration = EmployeeIDConfiguration.objects.create(
            organization=self.organization,
            pattern="{COMPANY}-{SEQUENCE}",
            is_active=True,
            created_by=self.hr_user,
            updated_by=self.hr_user,
        )

        # ---------------------------------------------------------
        # 6. Leave type and published policy
        # ---------------------------------------------------------
        self.leave_type = LeaveType.objects.create(
            organization=self.organization,
            code="CASUAL",
            name="Casual Leave",
        )

        policy = LeavePolicy.objects.create(
            organization=self.organization,
            code="ONBINTPOLICY",
            name="Onboarding Integration Policy",
            is_active=True,
        )

        version = LeavePolicyVersion.objects.create(
            policy=policy,
            version_number=1,
            effective_from=date(2027, 1, 1),
        )

        self.rule = LeavePolicyRule.objects.create(
            version=version,
            leave_type=self.leave_type,
            department=self.department,
            designation=self.designation,
            employee_type="FULL_TIME",
            probation_condition=(
                LeavePolicyRule.ProbationCondition.ANY
            ),
            monthly_accrual_days=Decimal("1.50"),
            accrual_timing=LeavePolicyRule.AccrualTiming.MONTH_END,
            is_active=True,
        )

        version.status = LeavePolicyVersion.Status.PUBLISHED
        version.published_by = self.publisher
        version.published_at = timezone.now()
        version.save()

        # ---------------------------------------------------------
        # 7. Dates for the integration scenario
        # ---------------------------------------------------------
        self.joining_date = date(2026, 1, 1)
        self.probation_end_date = date(2026, 12, 31)

        self.accrual_date = date(2027, 3, 31)
        self.period_start = date(2027, 1, 1)
        self.period_end = date(2027, 12, 31)

    def test_onboarding_then_monthly_leave_accrual(self):

        # =========================================================
        # STEP 1: HR creates the employee using the real service.
        # =========================================================
        employee = create_employee(
            first_name="Integration",
            last_name="Employee",
            official_email="integration.employee@example.com",
            registered_mobile="9876543210",
            joining_date=self.joining_date,
            employee_type="FULL_TIME",
            department=self.department,
            designation=self.designation,
            branch=self.branch,
            probation_end_date=self.probation_end_date,
            created_by=self.hr_user,
        )

        employee.refresh_from_db()

        self.assertEqual(
            employee.status,
            Employee.Status.PENDING_ONBOARDING,
        )
        self.assertIsNotNone(employee.onboarding_reference)
        self.assertIsNone(employee.employee_id)

        # Initial eligibility history must be created automatically.
        history = EmployeeEligibilityHistory.objects.filter(
            employee=employee,
        )

        self.assertEqual(history.count(), 1)

        initial_history = history.get()

        self.assertEqual(
            initial_history.source,
            EmployeeEligibilityHistory.Source.EMPLOYEE_CREATION,
        )
        self.assertEqual(
            initial_history.organization_id,
            self.organization.pk,
        )
        self.assertEqual(
            initial_history.joining_date,
            self.joining_date,
        )
        self.assertEqual(
            initial_history.probation_end_date,
            self.probation_end_date,
        )
        self.assertEqual(
            initial_history.employee_type,
            "FULL_TIME",
        )
        self.assertEqual(
            initial_history.department_id,
            self.department.pk,
        )
        self.assertEqual(
            initial_history.designation_id,
            self.designation.pk,
        )

        # Employee creation must not allocate leave.
        self.assertFalse(
            LeaveBalance.objects.filter(employee=employee).exists()
        )
        self.assertFalse(
            LeaveBalanceTransaction.objects.filter(
                employee=employee,
            ).exists()
        )

        # =========================================================
        # STEP 2: Prepare the employee at the submitted-onboarding
        # stage.
        #
        # Account activation itself is outside this test's scope.
        # We simulate its successful completion here.
        # =========================================================
        employee.user.is_active = True
        employee.user.save(update_fields=["is_active"])

        employee.status = Employee.Status.ONBOARDING_SUBMITTED
        employee.save(update_fields=["status", "updated_at"])

        # =========================================================
        # STEP 3: Create and verify the required document.
        # =========================================================
        document = EmployeeDocument.objects.create(
            employee=employee,
            document_requirement=self.document_requirement,
            file=SimpleUploadedFile(
                "integration_identity.txt",
                b"Integration test document",
                content_type="text/plain",
            ),
            status=EmployeeDocument.Status.PENDING_VERIFICATION,
            uploaded_by=self.hr_user,
        )

        self.addCleanup(document.file.delete, save=False)

        verified_document = verify_employee_document(
            document_id=document.pk,
            verified_by=self.hr_user,
        )

        self.assertEqual(
            verified_document.status,
            EmployeeDocument.Status.VERIFIED,
        )
        self.assertEqual(
            verified_document.verified_by_id,
            self.hr_user.pk,
        )

        employee.refresh_from_db()

        self.assertEqual(
            employee.status,
            Employee.Status.PENDING_APPROVAL,
        )

        # =========================================================
        # STEP 4: Approve onboarding using the real service.
        # =========================================================
        approved_employee = approve_employee_onboarding(
            employee=employee,
            approved_by=self.hr_user,
        )

        approved_employee.refresh_from_db()

        self.assertEqual(
            approved_employee.status,
            Employee.Status.ACTIVE,
        )
        self.assertTrue(approved_employee.employee_id)
        self.assertEqual(
            approved_employee.employee_id_configuration_id,
            self.id_configuration.pk,
        )

        # Approval must not allocate leave.
        self.assertFalse(
            LeaveBalance.objects.filter(
                employee=approved_employee,
            ).exists()
        )
        self.assertFalse(
            LeaveBalanceTransaction.objects.filter(
                employee=approved_employee,
            ).exists()
        )

        # Approval must not replace or duplicate eligibility history.
        self.assertEqual(
            EmployeeEligibilityHistory.objects.filter(
                employee=approved_employee,
            ).count(),
            1,
        )

        # =========================================================
        # STEP 5: Run monthly accrual independently.
        # =========================================================
        accrual_transaction = accrue_monthly_leave(
            employee=approved_employee,
            rule=self.rule,
            accrual_date=self.accrual_date,
            period_start=self.period_start,
            period_end=self.period_end,
        )

        self.assertIsNotNone(accrual_transaction)

        balance = LeaveBalance.objects.get(
            employee=approved_employee,
            leave_type=self.leave_type,
            period_start=self.period_start,
            period_end=self.period_end,
        )

        self.assertEqual(
            balance.entitled_days,
            Decimal("1.50"),
        )

        self.assertEqual(
            accrual_transaction.transaction_type,
            LeaveBalanceTransaction.TransactionType.ACCRUAL,
        )
        self.assertEqual(
            accrual_transaction.days,
            Decimal("1.50"),
        )

        self.assertEqual(
            LeaveBalanceTransaction.objects.filter(
                employee=approved_employee,
                transaction_type=(
                    LeaveBalanceTransaction.TransactionType.ACCRUAL
                ),
            ).count(),
            1,
        )

        # =========================================================
        # STEP 6: Repeating the same accrual must not duplicate it.
        # =========================================================
        repeated_transaction = accrue_monthly_leave(
            employee=approved_employee,
            rule=self.rule,
            accrual_date=self.accrual_date,
            period_start=self.period_start,
            period_end=self.period_end,
        )

        self.assertEqual(
            repeated_transaction.pk,
            accrual_transaction.pk,
        )

        balance.refresh_from_db()

        self.assertEqual(
            balance.entitled_days,
            Decimal("1.50"),
        )

        self.assertEqual(
            LeaveBalanceTransaction.objects.filter(
                employee=approved_employee,
                transaction_type=(
                    LeaveBalanceTransaction.TransactionType.ACCRUAL
                ),
            ).count(),
            1,
        )

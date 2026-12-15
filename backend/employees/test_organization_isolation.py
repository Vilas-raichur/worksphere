

from datetime import date
from types import SimpleNamespace

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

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
    EmployeeIDConfiguration,
    EmployeeIDSequence,
    OnboardingCorrectionItem,
    OnboardingCorrectionRequest,
    OnboardingReferenceSequence,
)
from employees.services import (
    create_employee,
    generate_employee_id,
    get_active_employee_id_configuration,
    get_next_employee_id_sequence,
    verify_employee_document,
)
from employees.views import (
    ApproveOnboardingAPIView,
    EmployeeCreateAPIView,
    OnboardingCorrectionRequestCreateAPIView,
    StartOnboardingCorrectionsAPIView,
    ResubmitOnboardingAPIView,
    ResolveOnboardingCorrectionItemAPIView,
    VerifyOnboardingCorrectionAPIView,
    ResendEmployeeActivationAPIView,
    VerifyEmployeeDocumentAPIView,
)


User = get_user_model()



class OrganizationIsolationServiceTests(TestCase):

    def setUp(self):
        self.factory = APIRequestFactory()
        self.employee_create_view = EmployeeCreateAPIView.as_view()

        self.organization_a = Organization.objects.create(
            name="Organization A",
            code="ORGA",
        )

        self.organization_b = Organization.objects.create(
            name="Organization B",
            code="ORGB",
        )

        self.hr_user = User.objects.create_user(
            username="org_isolation_hr",
            password="TestOnly-Valid-123!",
        )

        UserProfile.objects.create(
            user=self.hr_user,
            organization=self.organization_a,
            role=UserProfile.Role.HR,
        )

        self.department_a = Department.objects.create(
            organization=self.organization_a,
            name="Department A",
            code="DEPTA",
        )

        self.department_b = Department.objects.create(
            organization=self.organization_b,
            name="Department B",
            code="DEPTB",
        )

        self.designation_a = Designation.objects.create(
            organization=self.organization_a,
            name="Designation A",
            code="DESIGA",
        )

        self.designation_b = Designation.objects.create(
            organization=self.organization_b,
            name="Designation B",
            code="DESIGB",
        )

        self.branch_a = Branch.objects.create(
            organization=self.organization_a,
            name="Branch A",
            code="BRA",
            state="Karnataka",
            city="Mysuru",
        )

        self.branch_b = Branch.objects.create(
            organization=self.organization_b,
            name="Branch B",
            code="BRB",
            state="Karnataka",
            city="Bengaluru",
        )

        self.configuration_a = (
            EmployeeIDConfiguration.objects.create(
                organization=self.organization_a,
                pattern="{COMPANY}-{SEQUENCE}",
                is_active=True,
                created_by=self.hr_user,
                updated_by=self.hr_user,
            )
        )

        self.configuration_b = (
            EmployeeIDConfiguration.objects.create(
                organization=self.organization_b,
                pattern="{COMPANY}-{SEQUENCE}",
                is_active=True,
                created_by=self.hr_user,
                updated_by=self.hr_user,
            )
        )

    def post_employee_create(self, payload):
        request = self.factory.post(
            "/employees/",
            payload,
            format="json",
        )
        force_authenticate(request, user=self.hr_user)
        return self.employee_create_view(request)

    def test_approval_api_rejects_foreign_organization_employee(self):
        foreign_employee = Employee.objects.create(
            organization=self.organization_b,
            first_name="Foreign",
            last_name="Approval",
            official_email="foreign.approval@example.com",
            registered_mobile="9876543213",
            joining_date=date(2026, 1, 1),
            employee_type="FULL_TIME",
            department=self.department_b,
            designation=self.designation_b,
            branch=self.branch_b,
            onboarding_reference="ONB-FOREIGN-001",
            status="PENDING_APPROVAL",
        )

        view = ApproveOnboardingAPIView.as_view()

        request = self.factory.post(
            "/employees/onboarding/approve/",
            {
                "onboarding_reference": foreign_employee.onboarding_reference,
            },
            format="json",
        )
        force_authenticate(request, user=self.hr_user)

        response = view(request)

        self.assertEqual(response.status_code, 400)
        self.assertIn("onboarding_reference", response.data)

        foreign_employee.refresh_from_db()

        self.assertEqual(foreign_employee.organization_id, self.organization_b.pk)
        self.assertEqual(foreign_employee.status, "PENDING_APPROVAL")
        self.assertFalse(foreign_employee.employee_id)

    def test_onboarding_correction_apis_reject_foreign_organization_records(self):
        # Create a foreign employee whose onboarding is submitted.
        foreign_employee = Employee.objects.create(
            organization=self.organization_b,
            first_name="Foreign",
            last_name="Correction",
            official_email="foreign.correction@example.com",
            registered_mobile="9876543214",
            joining_date=date(2026, 1, 1),
            employee_type="FULL_TIME",
            department=self.department_b,
            designation=self.designation_b,
            branch=self.branch_b,
            onboarding_reference="ONB-ORG-B-001",
            status=Employee.Status.ONBOARDING_SUBMITTED,
        )

        # Create a real pending-verification correction request.
        foreign_request = OnboardingCorrectionRequest.objects.create(
            employee=foreign_employee,
            requested_by=self.hr_user,
            status=OnboardingCorrectionRequest.Status.PENDING_VERIFICATION,
        )

        item_type_field = OnboardingCorrectionItem._meta.get_field(
            "item_type"
        )
        item_type = list(item_type_field.choices)[0][0]

        foreign_item = OnboardingCorrectionItem.objects.create(
            correction_request=foreign_request,
            item_type=item_type,
            field_name="first_name",
            instruction="Please correct the employee name.",
            status=OnboardingCorrectionItem.Status.PENDING,
        )

        # 1. HR from Organization A cannot create a correction
        # request for an employee in Organization B.
        request = self.factory.post(
            "/employees/onboarding/corrections/create/",
            {
                "onboarding_reference": foreign_employee.onboarding_reference,
                "correction_items": [
                    {
                        "item_type": item_type,
                        "field_name": "first_name",
                        "instruction": "Correct the employee name.",
                    }
                ],
            },
            format="json",
        )
        force_authenticate(request, user=self.hr_user)

        response = OnboardingCorrectionRequestCreateAPIView.as_view()(request)

        self.assertEqual(response.status_code, 404)

        # 2. HR cannot start corrections for another employee.
        request = self.factory.post(
            "/employees/onboarding/corrections/start/",
            {
                "onboarding_reference": foreign_employee.onboarding_reference,
            },
            format="json",
        )
        force_authenticate(request, user=self.hr_user)

        response = StartOnboardingCorrectionsAPIView.as_view()(request)

        self.assertEqual(response.status_code, 400)

        # 3. HR cannot resubmit another employee's onboarding.
        resubmit_employee = Employee.objects.create(
            organization=self.organization_b,
            first_name="Foreign",
            last_name="Resubmit",
            official_email="foreign.resubmit@example.com",
            registered_mobile="9876543215",
            joining_date=date(2026, 1, 1),
            employee_type="FULL_TIME",
            department=self.department_b,
            designation=self.designation_b,
            branch=self.branch_b,
            onboarding_reference="ONB-ORG-B-002",
            status=Employee.Status.ONBOARDING_IN_PROGRESS,
        )

        request = self.factory.post(
            "/employees/onboarding/resubmit/",
            {
                "onboarding_reference": resubmit_employee.onboarding_reference,
            },
            format="json",
        )
        force_authenticate(request, user=self.hr_user)

        response = ResubmitOnboardingAPIView.as_view()(request)

        self.assertEqual(response.status_code, 400)

        # 4. HR from Organization A cannot resolve an item
        # belonging to Organization B.
        request = self.factory.post(
            "/employees/onboarding/corrections/resolve/",
            {
                "correction_item_id": foreign_item.pk,
            },
            format="json",
        )
        force_authenticate(request, user=self.hr_user)

        response = ResolveOnboardingCorrectionItemAPIView.as_view()(request)

        self.assertEqual(response.status_code, 400)

        # 5. HR from Organization A cannot verify a correction
        # request belonging to Organization B.
        request = self.factory.post(
            "/employees/onboarding/corrections/verify/",
            {
                "correction_request_id": foreign_request.pk,
            },
            format="json",
        )
        force_authenticate(request, user=self.hr_user)

        response = VerifyOnboardingCorrectionAPIView.as_view()(request)

        self.assertEqual(response.status_code, 400)

        # Confirm that rejected requests did not modify foreign records.
        foreign_employee.refresh_from_db()
        resubmit_employee.refresh_from_db()
        foreign_request.refresh_from_db()
        foreign_item.refresh_from_db()

        self.assertEqual(
            foreign_employee.status,
            Employee.Status.ONBOARDING_SUBMITTED,
        )
        self.assertEqual(
            resubmit_employee.status,
            Employee.Status.ONBOARDING_IN_PROGRESS,
        )
        self.assertEqual(
            foreign_request.status,
            OnboardingCorrectionRequest.Status.PENDING_VERIFICATION,
        )
        self.assertEqual(
            foreign_item.status,
            OnboardingCorrectionItem.Status.PENDING,
        )

    def test_employee_create_api_rejects_foreign_organization_relations(self):
        foreign_manager = Employee.objects.create(
            organization=self.organization_b,
            first_name="Foreign",
            last_name="Manager",
            official_email="foreign.manager@example.com",
            registered_mobile="9876543211",
            joining_date=date(2026, 1, 1),
            employee_type="FULL_TIME",
            department=self.department_b,
            designation=self.designation_b,
            branch=self.branch_b,
        )

        base_payload = {
            "first_name": "API",
            "last_name": "Isolation",
            "official_email": "api.isolation@example.com",
            "registered_mobile": "9876543212",
            "joining_date": "2026-01-01",
            "employee_type": "FULL_TIME",
            "department": self.department_a.pk,
            "designation": self.designation_a.pk,
            "branch": self.branch_a.pk,
        }

        foreign_relations = {
            "department": self.department_b.pk,
            "designation": self.designation_b.pk,
            "branch": self.branch_b.pk,
            "manager": foreign_manager.pk,
        }

        for field, foreign_id in foreign_relations.items():
            with self.subTest(field=field):
                payload = base_payload.copy()
                payload["official_email"] = (
                    f"api.isolation.{field}@example.com"
                )
                payload[field] = foreign_id

                response = self.post_employee_create(payload)

                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)

                self.assertFalse(
                    OnboardingReferenceSequence.objects.exists(),
                    "A foreign-organization relation must be rejected "
                    "before an onboarding reference is allocated.",
                )

    def make_employee_for_id_generation(self):
        return SimpleNamespace(
            organization=self.organization_a,
            organization_id=self.organization_a.pk,
            branch=self.branch_a,
            department=self.department_a,
            joining_date=date(2026, 1, 1),
        )

    def test_employee_id_sequences_are_independent_per_organization(self):
        first_a = get_next_employee_id_sequence(
            self.organization_a
        )
        first_b = get_next_employee_id_sequence(
            self.organization_b
        )
        second_a = get_next_employee_id_sequence(
            self.organization_a
        )

        self.assertEqual(first_a, 1)
        self.assertEqual(first_b, 1)
        self.assertEqual(second_a, 2)

        self.assertEqual(
            EmployeeIDSequence.objects.get(
                organization=self.organization_a
            ).last_number,
            2,
        )

        self.assertEqual(
            EmployeeIDSequence.objects.get(
                organization=self.organization_b
            ).last_number,
            1,
        )

    def test_active_employee_id_configuration_is_organization_scoped(self):
        configuration_a = get_active_employee_id_configuration(
            self.organization_a
        )

        configuration_b = get_active_employee_id_configuration(
            self.organization_b
        )

        self.assertEqual(
            configuration_a.pk,
            self.configuration_a.pk,
        )

        self.assertEqual(
            configuration_b.pk,
            self.configuration_b.pk,
        )

        self.assertNotEqual(
            configuration_a.organization_id,
            configuration_b.organization_id,
        )

    def test_other_organizations_configuration_cannot_generate_employee_id(self):
        employee = self.make_employee_for_id_generation()

        with self.assertRaisesRegex(
            ValueError,
            "does not belong",
        ):
            generate_employee_id(
                employee,
                configuration=self.configuration_b,
            )

        self.assertFalse(
            EmployeeIDSequence.objects.filter(
                organization=self.organization_a,
            ).exists()
        )

    def test_employee_id_generation_uses_own_organization_configuration(self):
        employee = self.make_employee_for_id_generation()

        generated_id = generate_employee_id(
            employee,
            configuration=self.configuration_a,
        )

        self.assertEqual(generated_id, "ORGA-001")

        self.assertEqual(
            EmployeeIDSequence.objects.get(
                organization=self.organization_a,
            ).last_number,
            1,
        )

        self.assertFalse(
            EmployeeIDSequence.objects.filter(
                organization=self.organization_b,
            ).exists()
        )

    def test_cross_organization_relations_are_rejected_before_reference_allocation(self):
        invalid_relations = [
            (
                "department",
                self.department_b,
                "department",
            ),
            (
                "designation",
                self.designation_b,
                "designation",
            ),
            (
                "branch",
                self.branch_b,
                "branch",
            ),
            (
                "manager",
                SimpleNamespace(
                    organization_id=self.organization_b.pk,
                ),
                "manager",
            ),
        ]

        reference_sequence_before = list(
            OnboardingReferenceSequence.objects.values_list(
                "last_number",
                flat=True,
            )
        )

        for relation_name, invalid_record, expected_label in invalid_relations:
            arguments = {
                "first_name": "Isolation",
                "last_name": "Test",
                "official_email": (
                    f"isolation.{relation_name}@example.com"
                ),
                "registered_mobile": "9876543210",
                "joining_date": date(2026, 1, 1),
                "employee_type": "FULL_TIME",
                "department": self.department_a,
                "designation": self.designation_a,
                "branch": self.branch_a,
                "created_by": self.hr_user,
            }

            arguments[relation_name] = invalid_record

            with self.subTest(relation=relation_name):
                with self.assertRaisesRegex(
                    ValueError,
                    expected_label,
                ):
                    create_employee(**arguments)

        reference_sequence_after = list(
            OnboardingReferenceSequence.objects.values_list(
                "last_number",
                flat=True,
            )
        )

        self.assertEqual(
            reference_sequence_after,
            reference_sequence_before,
        )

        self.assertFalse(
            OnboardingReferenceSequence.objects.exists()
        )




class OrganizationDocumentVerificationIsolationTests(TestCase):

    def setUp(self):
        self.factory = APIRequestFactory()
        self.document_view = VerifyEmployeeDocumentAPIView.as_view()
        self.organization_a = Organization.objects.create(
            name="Document Organization A",
            code="DOCA",
        )

        self.organization_b = Organization.objects.create(
            name="Document Organization B",
            code="DOCB",
        )

        self.hr_user = User.objects.create_user(
            username="document_org_a_hr",
            password="TestOnly-Valid-123!",
        )

        UserProfile.objects.create(
            user=self.hr_user,
            organization=self.organization_a,
            role=UserProfile.Role.HR,
        )

        self.unauthorized_user = User.objects.create_user(
            username="document_org_a_admin",
            password="TestOnly-Valid-123!",
        )

        UserProfile.objects.create(
            user=self.unauthorized_user,
            organization=self.organization_a,
            role=UserProfile.Role.ADMIN,
        )

        self.department_a = Department.objects.create(
            organization=self.organization_a,
            name="Document Department A",
            code="DOCA_DEPT",
        )

        self.department_b = Department.objects.create(
            organization=self.organization_b,
            name="Document Department B",
            code="DOCB_DEPT",
        )

        self.designation_a = Designation.objects.create(
            organization=self.organization_a,
            name="Document Designation A",
            code="DOCA_DES",
        )

        self.designation_b = Designation.objects.create(
            organization=self.organization_b,
            name="Document Designation B",
            code="DOCB_DES",
        )

        self.branch_a = Branch.objects.create(
            organization=self.organization_a,
            name="Document Branch A",
            code="DOCA_BR",
            state="Karnataka",
            city="Mysuru",
        )

        self.branch_b = Branch.objects.create(
            organization=self.organization_b,
            name="Document Branch B",
            code="DOCB_BR",
            state="Karnataka",
            city="Bengaluru",
        )

        self.requirement_a = DocumentRequirement.objects.create(
            organization=self.organization_a,
            code="ID_PROOF",
            name="Identity Proof",
            is_required=True,
            is_active=True,
        )

        self.requirement_b = DocumentRequirement.objects.create(
            organization=self.organization_b,
            code="ID_PROOF",
            name="Identity Proof",
            is_required=True,
            is_active=True,
        )

        DepartmentApprover.objects.create(
            organization=self.organization_a,
            department=self.department_a,
            hr_user=self.hr_user,
            is_active=True,
        )

    def create_employee(self, organization, department, designation, branch, email, status=None):
        employee = Employee.objects.create(
            organization=organization,
            first_name="Document",
            last_name="Test",
            official_email=email,
            registered_mobile="9876543210",
            joining_date=date(2026, 1, 1),
            employee_type="FULL_TIME",
            department=department,
            designation=designation,
            branch=branch,
            status=status or Employee.Status.ONBOARDING_IN_PROGRESS,
        )
        return employee

    def create_document(self, employee, requirement):
        document = EmployeeDocument.objects.create(
            employee=employee,
            document_requirement=requirement,
            file=SimpleUploadedFile(
                "identity-proof.txt",
                b"test document content",
                content_type="text/plain",
            ),
            uploaded_by=self.hr_user,
        )

        # Remove the test file from storage after each test.
        self.addCleanup(document.file.delete, save=False)

        return document

    def create_employee_a(self, email, status=None):
        return self.create_employee(
            organization=self.organization_a,
            department=self.department_a,
            designation=self.designation_a,
            branch=self.branch_a,
            email=email,
            status=status,
        )

    def create_employee_b(self, email, status=None):
        return self.create_employee(
            organization=self.organization_b,
            department=self.department_b,
            designation=self.designation_b,
            branch=self.branch_b,
            email=email,
            status=status,
        )

    def post_document_verification(self, user, document_id):
        request = self.factory.post(
            "/employees/documents/verify/",
            {
                "document_id": document_id,
            },
            format="json",
        )

        force_authenticate(request, user=user)

        return self.document_view(request)

    def test_authorized_hr_can_verify_same_organization_document(self):
        employee = self.create_employee_a(
            "same.org.document@example.com",
        )

        document = self.create_document(
            employee,
            self.requirement_a,
        )

        verified_document = verify_employee_document(
            document_id=document.pk,
            verified_by=self.hr_user,
        )

        self.assertEqual(verified_document.pk, document.pk)

        document.refresh_from_db()

        self.assertEqual(
            document.status,
            EmployeeDocument.Status.VERIFIED,
        )
        self.assertEqual(document.verified_by, self.hr_user)
        self.assertIsNotNone(document.verified_at)


    def test_api_rejects_foreign_organization_document(self):
        employee = self.create_employee_b(
            "foreign.api.document@example.com",
        )

        document = self.create_document(
            employee,
            self.requirement_b,
        )

        response = self.post_document_verification(
            self.hr_user,
            document.pk,
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["error"],
            "Employee document does not exist.",
        )

        document.refresh_from_db()

        self.assertEqual(
            document.status,
            EmployeeDocument.Status.PENDING_VERIFICATION,
        )

    def test_api_returns_same_error_for_foreign_and_nonexistent_document(self):
        employee = self.create_employee_b(
            "foreign.api.error@example.com",
        )

        foreign_document = self.create_document(
            employee,
            self.requirement_b,
        )

        responses = [
            self.post_document_verification(
                self.hr_user,
                foreign_document.pk,
            ),
            self.post_document_verification(
                self.hr_user,
                999999999,
            ),
        ]

        self.assertEqual(
            responses[0].status_code,
            responses[1].status_code,
        )

        self.assertEqual(
            responses[0].data,
            responses[1].data,
        )

        self.assertEqual(
            responses[0].data["error"],
            "Employee document does not exist.",
        )

    def test_hr_cannot_verify_another_organizations_document(self):
        employee = self.create_employee_b(
            "foreign.org.document@example.com",
        )

        document = self.create_document(
            employee,
            self.requirement_b,
        )

        with self.assertRaisesRegex(
            ValueError,
            "Employee document does not exist.",
        ):
            verify_employee_document(
                document_id=document.pk,
                verified_by=self.hr_user,
            )

        document.refresh_from_db()

        self.assertEqual(
            document.status,
            EmployeeDocument.Status.PENDING_VERIFICATION,
        )
        self.assertIsNone(document.verified_by)
        self.assertIsNone(document.verified_at)

    def test_foreign_and_nonexistent_document_ids_return_same_error(self):
        employee = self.create_employee_b(
            "foreign.error.document@example.com",
        )

        foreign_document = self.create_document(
            employee,
            self.requirement_b,
        )

        errors = []

        for document_id in (
            foreign_document.pk,
            999999999,
        ):
            with self.subTest(document_id=document_id):
                with self.assertRaises(ValueError) as context:
                    verify_employee_document(
                        document_id=document_id,
                        verified_by=self.hr_user,
                    )

                errors.append(str(context.exception))

        self.assertEqual(errors[0], errors[1])
        self.assertEqual(
            errors[0],
            "Employee document does not exist.",
        )

    def test_unauthorized_same_organization_user_cannot_verify_document(self):
        employee = self.create_employee_a(
            "unauthorized.org.document@example.com",
        )

        document = self.create_document(
            employee,
            self.requirement_a,
        )

        with self.assertRaises(PermissionError):
            verify_employee_document(
                document_id=document.pk,
                verified_by=self.unauthorized_user,
            )

        document.refresh_from_db()

        self.assertEqual(
            document.status,
            EmployeeDocument.Status.PENDING_VERIFICATION,
        )
        self.assertIsNone(document.verified_by)
        self.assertIsNone(document.verified_at)

    def test_final_required_document_moves_employee_to_pending_approval(self):
        employee = self.create_employee_a(
            "final.document@example.com",
            status=Employee.Status.ONBOARDING_SUBMITTED,
        )

        document = self.create_document(
            employee,
            self.requirement_a,
        )

        verify_employee_document(
            document_id=document.pk,
            verified_by=self.hr_user,
        )

        employee.refresh_from_db()

        self.assertEqual(
            employee.status,
            Employee.Status.PENDING_APPROVAL,
        )
        self.assertEqual(employee.updated_by, self.hr_user)

        document.refresh_from_db()

        self.assertEqual(
            document.status,
            EmployeeDocument.Status.VERIFIED,
        )




class OrganizationActivationResendIsolationAPITests(TestCase):

    def setUp(self):
        self.factory = APIRequestFactory()
        self.view = ResendEmployeeActivationAPIView.as_view()

        self.organization_a = Organization.objects.create(
            name="Activation Organization A",
            code="ACTA",
        )

        self.organization_b = Organization.objects.create(
            name="Activation Organization B",
            code="ACTB",
        )

        self.hr_user = User.objects.create_user(
            username="activation_org_a_hr",
            password="TestOnly-Valid-123!",
        )

        UserProfile.objects.create(
            user=self.hr_user,
            organization=self.organization_a,
            role=UserProfile.Role.HR,
        )

        self.unauthorized_user = User.objects.create_user(
            username="activation_org_a_employee",
            password="TestOnly-Valid-123!",
        )

        UserProfile.objects.create(
            user=self.unauthorized_user,
            organization=self.organization_a,
            role=UserProfile.Role.EMPLOYEE,
        )

        self.department_a = Department.objects.create(
            organization=self.organization_a,
            name="Activation Department A",
            code="ACTA_DEPT",
        )

        self.department_b = Department.objects.create(
            organization=self.organization_b,
            name="Activation Department B",
            code="ACTB_DEPT",
        )

        self.designation_a = Designation.objects.create(
            organization=self.organization_a,
            name="Activation Designation A",
            code="ACTA_DES",
        )

        self.designation_b = Designation.objects.create(
            organization=self.organization_b,
            name="Activation Designation B",
            code="ACTB_DES",
        )

        self.branch_a = Branch.objects.create(
            organization=self.organization_a,
            name="Activation Branch A",
            code="ACTA_BR",
            state="Karnataka",
            city="Mysuru",
        )

        self.branch_b = Branch.objects.create(
            organization=self.organization_b,
            name="Activation Branch B",
            code="ACTB_BR",
            state="Karnataka",
            city="Bengaluru",
        )

        DepartmentApprover.objects.create(
            organization=self.organization_a,
            department=self.department_a,
            hr_user=self.hr_user,
            is_active=True,
        )

        self.employee_user_a = User.objects.create_user(
            username="activation_employee_a",
            password="TestOnly-Valid-123!",
            is_active=False,
        )

        self.employee_user_b = User.objects.create_user(
            username="activation_employee_b",
            password="TestOnly-Valid-123!",
            is_active=False,
        )

        self.employee_a = self.create_employee(
            organization=self.organization_a,
            department=self.department_a,
            designation=self.designation_a,
            branch=self.branch_a,
            user=self.employee_user_a,
            email="activation.employee.a@example.com",
            onboarding_reference="ACTA-000001",
        )

        self.employee_b = self.create_employee(
            organization=self.organization_b,
            department=self.department_b,
            designation=self.designation_b,
            branch=self.branch_b,
            user=self.employee_user_b,
            email="activation.employee.b@example.com",
            onboarding_reference="ACTB-000001",
        )

    def create_employee(
        self,
        organization,
        department,
        designation,
        branch,
        user,
        email,
        onboarding_reference,
        is_active_status=False,
    ):
        return Employee.objects.create(
            organization=organization,
            first_name="Activation",
            last_name="Test",
            official_email=email,
            registered_mobile="9876543210",
            joining_date=date(2026, 1, 1),
            employee_type="FULL_TIME",
            department=department,
            designation=designation,
            branch=branch,
            user=user,
            onboarding_reference=onboarding_reference,
            status=Employee.Status.PENDING_ONBOARDING,
        )

    def post_resend(self, user, onboarding_reference):
        request = self.factory.post(
            "/activation/resend/",
            {
                "onboarding_reference": onboarding_reference,
            },
            format="json",
        )

        force_authenticate(request, user=user)

        return self.view(request)

    def test_assigned_hr_can_resend_same_organization_activation(self):
        with (
            patch(
                "employees.services.create_employee_activation_token",
                return_value=("test-raw-token", object()),
            ),
            patch(
                "employees.services.send_employee_activation_notification",
            ) as mock_notification,
        ):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.post_resend(
                    self.hr_user,
                    self.employee_a.onboarding_reference,
                )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.data["onboarding_reference"],
            self.employee_a.onboarding_reference,
        )

        self.assertEqual(
            response.data["account_status"],
            "PENDING_ACTIVATION",
        )

        mock_notification.assert_called_once_with(
            employee=self.employee_a,
            raw_token="test-raw-token",
        )

    def test_hr_cannot_resend_foreign_organizations_activation(self):
        response = self.post_resend(
            self.hr_user,
            self.employee_b.onboarding_reference,
        )

        self.assertEqual(response.status_code, 400)

        self.assertEqual(
            response.data["onboarding_reference"][0],
            "Employee with this onboarding reference does not exist.",
        )

    def test_foreign_and_nonexistent_references_return_same_error(self):
        errors = []

        references = [
            self.employee_b.onboarding_reference,
            "ACTA-NONEXISTENT",
        ]

        for reference in references:
            with self.subTest(reference=reference):
                response = self.post_resend(
                    self.hr_user,
                    reference,
                )

                self.assertEqual(response.status_code, 400)
                errors.append(response.data)

        self.assertEqual(errors[0], errors[1])

    def test_same_organization_employee_cannot_resend_activation(self):
        response = self.post_resend(
            self.unauthorized_user,
            self.employee_a.onboarding_reference,
        )

        self.assertEqual(response.status_code, 403)

    def test_activation_resend_rejects_already_active_account(self):
        self.employee_user_a.is_active = True
        self.employee_user_a.save(update_fields=["is_active"])

        response = self.post_resend(
            self.hr_user,
            self.employee_a.onboarding_reference,
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data["non_field_errors"][0],
            "Employee account is already active.",
        )

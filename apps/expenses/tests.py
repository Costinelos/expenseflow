from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .exceptions import ExpensePolicyViolation, InvalidStatusTransition
from .models import Expense, ExpenseCategory
from .policies import can_approve, can_edit_or_delete, can_reimburse, can_submit
from .services import approve_expense, reimburse_expense, reject_expense, submit_expense

User = get_user_model()


class ExpensePoliciesAndServicesTests(TestCase):
    def setUp(self):
        self.employee = User.objects.create_user(
            email="emp.unit@expenseflow.com",
            password="Password123!",
            role="EMPLOYEE",
        )
        self.manager = User.objects.create_user(
            email="mgr.unit@expenseflow.com",
            password="Password123!",
            role="MANAGER",
            approval_limit=Decimal("500.00"),
        )
        self.finance = User.objects.create_user(
            email="fin.unit@expenseflow.com",
            password="Password123!",
            role="FINANCE",
        )
        self.category = ExpenseCategory.objects.create(
            name="Cloud & Hosting",
            monthly_budget=Decimal("800.00"),
        )
        self.expense = Expense.objects.create(
            user=self.employee,
            category=self.category,
            title="AWS Staging",
            amount=Decimal("300.00"),
            currency="RON",
            expense_date="2026-11-15",
            status=Expense.Status.DRAFT,
        )

    def test_pure_policies_lifecycle(self):
        self.assertTrue(can_edit_or_delete(self.employee, self.expense))
        self.assertTrue(can_submit(self.employee, self.expense))
        self.assertFalse(can_edit_or_delete(self.manager, self.expense))

        submit_expense(actor=self.employee, expense_id=self.expense.id)
        self.expense.refresh_from_db()
        self.assertFalse(can_edit_or_delete(self.employee, self.expense))

        allowed, _ = can_approve(self.manager, self.expense)
        self.assertTrue(allowed)

        # Self-approval is always forbidden even for managers
        own_mgr_expense = Expense.objects.create(
            user=self.manager,
            category=self.category,
            title="Manager Self Expense",
            amount=Decimal("100.00"),
            currency="RON",
            expense_date="2026-11-15",
            status=Expense.Status.SUBMITTED,
        )
        allowed_self, reason = can_approve(self.manager, own_mgr_expense)
        self.assertFalse(allowed_self)
        self.assertIn("own expense", reason)

    def test_category_monthly_budget_policy_enforced(self):
        Expense.objects.create(
            user=self.employee,
            category=self.category,
            title="Existing Approved Spend",
            amount=Decimal("600.00"),
            currency="RON",
            expense_date="2026-11-10",
            status=Expense.Status.APPROVED,
        )
        submit_expense(actor=self.employee, expense_id=self.expense.id)
        with self.assertRaises(ExpensePolicyViolation):
            approve_expense(actor=self.manager, expense_id=self.expense.id)

    def test_invalid_transitions_raise_domain_exceptions(self):
        with self.assertRaises(InvalidStatusTransition):
            approve_expense(actor=self.manager, expense_id=self.expense.id)

        submit_expense(actor=self.employee, expense_id=self.expense.id)
        with self.assertRaises(InvalidStatusTransition):
            reject_expense(actor=self.manager, expense_id=self.expense.id, rejection_reason="   ")

    def test_reimburse_policy_and_service(self):
        submit_expense(actor=self.employee, expense_id=self.expense.id)
        approve_expense(actor=self.manager, expense_id=self.expense.id)
        self.expense.refresh_from_db()

        allowed_emp, _ = can_reimburse(self.employee, self.expense)
        self.assertFalse(allowed_emp)

        allowed_fin, _ = can_reimburse(self.finance, self.expense)
        self.assertTrue(allowed_fin)

        reimburse_expense(actor=self.finance, expense_id=self.expense.id)
        self.expense.refresh_from_db()
        self.assertEqual(self.expense.status, Expense.Status.REIMBURSED)


class ExpenseWorkflowTests(APITestCase):
    def setUp(self):
        self.employee = User.objects.create_user(
            email="angajat@expenseflow.com",
            password="parola123",
            role="EMPLOYEE",
        )
        self.other_employee = User.objects.create_user(
            email="coleg@expenseflow.com",
            password="parola123",
            role="EMPLOYEE",
        )
        self.manager = User.objects.create_user(
            email="manager@expenseflow.com",
            password="parola123",
            role="MANAGER",
            approval_limit=Decimal("1000.00"),
        )
        self.finance = User.objects.create_user(
            email="finance@expenseflow.com",
            password="parola123",
            role="FINANCE",
        )
        self.category = ExpenseCategory.objects.create(
            name="IT & Software",
            monthly_budget=Decimal("1000.00"),
        )
        self.expense = Expense.objects.create(
            user=self.employee,
            category=self.category,
            title="Licenta JetBrains",
            amount=Decimal("250.00"),
            currency="RON",
            expense_date="2026-11-12",
            status=Expense.Status.DRAFT,
        )

    def test_employee_cannot_create_category(self):
        self.client.force_authenticate(user=self.employee)
        url = reverse("expenses:category-list")
        response = self.client.post(url, {"name": "Protocol", "monthly_budget": "500.00"})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_manager_can_create_category(self):
        self.client.force_authenticate(user=self.manager)
        url = reverse("expenses:category-list")
        response = self.client.post(url, {"name": "Protocol", "monthly_budget": "500.00"})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_employee_cannot_approve_own_expense(self):
        self.expense.status = Expense.Status.SUBMITTED
        self.expense.save()

        self.client.force_authenticate(user=self.employee)
        url = reverse("expenses:expense-approve", kwargs={"pk": self.expense.id})
        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_idor_returns_404_for_other_employee(self):
        self.client.force_authenticate(user=self.other_employee)
        detail_url = reverse("expenses:expense-detail", kwargs={"pk": self.expense.id})
        response = self.client.get(detail_url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    @override_settings(
        CELERY_TASK_ALWAYS_EAGER=True,
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    def test_full_approval_reimbursement_workflow_and_audit_history(self):
        self.client.force_authenticate(user=self.employee)
        submit_url = reverse("expenses:expense-submit", kwargs={"pk": self.expense.id})
        res_submit = self.client.post(submit_url)
        self.assertEqual(res_submit.status_code, status.HTTP_200_OK)
        self.assertEqual(res_submit.data["status"], Expense.Status.SUBMITTED)

        self.client.force_authenticate(user=self.manager)
        approve_url = reverse("expenses:expense-approve", kwargs={"pk": self.expense.id})
        with self.captureOnCommitCallbacks(execute=True):
            res_approve = self.client.post(approve_url)
        self.assertEqual(res_approve.status_code, status.HTTP_200_OK)
        self.assertEqual(res_approve.data["status"], Expense.Status.APPROVED)

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("APPROVED", mail.outbox[0].subject)
        self.assertEqual(mail.outbox[0].to, [self.employee.email])

        # Finance reimburses approved expense
        self.client.force_authenticate(user=self.finance)
        reimburse_url = reverse("expenses:expense-reimburse", kwargs={"pk": self.expense.id})
        res_reimburse = self.client.post(reimburse_url)
        self.assertEqual(res_reimburse.status_code, status.HTTP_200_OK)
        self.assertEqual(res_reimburse.data["status"], Expense.Status.REIMBURSED)

        # Audit history endpoint records all transitions
        history_url = reverse("expenses:expense-history", kwargs={"pk": self.expense.id})
        res_history = self.client.get(history_url)
        self.assertEqual(res_history.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(res_history.data), 4)

        # Employee cannot edit finalized expense
        self.client.force_authenticate(user=self.employee)
        detail_url = reverse("expenses:expense-detail", kwargs={"pk": self.expense.id})
        res_edit = self.client.patch(detail_url, {"amount": "999.00"})
        self.assertEqual(res_edit.status_code, status.HTTP_400_BAD_REQUEST)

    def test_manager_cannot_approve_above_limit(self):
        self.manager.approval_limit = Decimal("100.00")
        self.manager.save()

        self.expense.status = Expense.Status.SUBMITTED
        self.expense.save()

        self.client.force_authenticate(user=self.manager)
        url = reverse("expenses:expense-approve", kwargs={"pk": self.expense.id})
        response = self.client.post(url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_reject_invalid_receipt_extension(self):
        self.client.force_authenticate(user=self.employee)
        url = reverse("expenses:expense-list")
        bad_file = SimpleUploadedFile("virus.exe", b"dummy content", content_type="application/octet-stream")
        response = self.client.post(
            url,
            {
                "category": self.category.id,
                "title": "Test Bon Invalid",
                "amount": "50.00",
                "currency": "RON",
                "expense_date": "2026-11-13",
                "receipt": bad_file,
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

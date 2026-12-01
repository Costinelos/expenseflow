from datetime import date
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from apps.expenses.models import Expense, ExpenseCategory

User = get_user_model()


class ReportsSummaryTests(APITestCase):
    def setUp(self):
        self.employee = User.objects.create_user(
            email="emp@test.com", password="Password123!", role=User.Role.EMPLOYEE
        )
        self.finance = User.objects.create_user(
            email="fin@test.com", password="Password123!", role=User.Role.FINANCE
        )
        self.category = ExpenseCategory.objects.create(
            name="Transport", monthly_budget=Decimal("1000.00")
        )
        Expense.objects.create(
            user=self.employee,
            category=self.category,
            title="Train ticket",
            amount=Decimal("150.00"),
            currency="RON",
            expense_date=date(2026, 11, 10),
            status=Expense.Status.APPROVED,
        )
        self.url = reverse("reports:summary")

    def test_employee_forbidden_from_reports(self):
        self.client.force_authenticate(user=self.employee)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_finance_can_view_summary_report(self):
        self.client.force_authenticate(user=self.finance)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["total_amount"], "150.00")
        self.assertEqual(response.data["total_count"], 1)
        self.assertEqual(response.data["by_category"][0]["category"], "Transport")

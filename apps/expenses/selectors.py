from decimal import Decimal
from django.db.models import QuerySet, Sum
from .models import Expense, ExpenseCategory


def get_visible_expenses(user) -> QuerySet[Expense]:
    role = (getattr(user, "role", None) or "").lower()
    base_qs = Expense.objects.select_related("user", "category", "approved_by")
    if role in ["admin", "manager", "finance"] or user.is_staff or user.is_superuser:
        return base_qs
    return base_qs.filter(user=user)


def get_category_monthly_spend(category: ExpenseCategory, year: int, month: int) -> Decimal:
    total = (
        Expense.objects.filter(
            category=category,
            expense_date__year=year,
            expense_date__month=month,
            status__in=[Expense.Status.APPROVED, Expense.Status.REIMBURSED],
        ).aggregate(total=Sum("amount"))["total"]
    )
    return total or Decimal("0.00")

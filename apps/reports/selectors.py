from decimal import Decimal
from django.db.models import Count, Sum
from django.db.models.functions import TruncMonth
from apps.expenses.models import Expense


def get_expense_summary():
    queryset = Expense.objects.all()

    totals = queryset.aggregate(
        total_amount=Sum("amount"),
        total_count=Count("id"),
    )

    by_status = [
        {
            "status": row["status"],
            "count": row["count"],
            "total": str(row["total"] or Decimal("0.00")),
        }
        for row in queryset.values("status")
        .annotate(count=Count("id"), total=Sum("amount"))
        .order_by("status")
    ]

    by_category = [
        {
            "category": row["category__name"],
            "count": row["count"],
            "total": str(row["total"] or Decimal("0.00")),
        }
        for row in queryset.values("category__name")
        .annotate(count=Count("id"), total=Sum("amount"))
        .order_by("-total")
    ]

    by_month = [
        {
            "month": row["month"].strftime("%Y-%m") if row["month"] else None,
            "count": row["count"],
            "total": str(row["total"] or Decimal("0.00")),
        }
        for row in queryset.annotate(month=TruncMonth("expense_date"))
        .values("month")
        .annotate(count=Count("id"), total=Sum("amount"))
        .order_by("-month")
    ]

    return {
        "total_amount": str(totals["total_amount"] or Decimal("0.00")),
        "total_count": totals["total_count"],
        "by_status": by_status,
        "by_category": by_category,
        "by_month": by_month,
    }

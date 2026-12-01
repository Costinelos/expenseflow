import csv
from django.db.models import Count, Sum
from django.http import HttpResponse
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .exceptions import ExpenseDomainError
from .filters import ExpenseFilter
from .models import ExpenseCategory
from .permissions import IsManagerOrAdmin
from .policies import can_edit_or_delete
from .selectors import get_visible_expenses
from .serializers import ExpenseCategorySerializer, ExpenseSerializer
from .services import (
    approve_expense,
    reimburse_expense,
    reject_expense,
    submit_expense,
)


class ExpenseCategoryViewSet(viewsets.ModelViewSet):
    queryset = ExpenseCategory.objects.filter(is_active=True)
    serializer_class = ExpenseCategorySerializer

    def get_permissions(self):
        if self.action in ["list", "retrieve"]:
            return [permissions.IsAuthenticated()]
        return [IsManagerOrAdmin()]


class ExpenseViewSet(viewsets.ModelViewSet):
    serializer_class = ExpenseSerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]
    filterset_class = ExpenseFilter
    search_fields = ["title", "description"]
    ordering_fields = ["amount", "expense_date", "created_at"]
    ordering = ["-expense_date"]

    def get_queryset(self):
        return get_visible_expenses(self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    def perform_update(self, serializer):
        instance = self.get_object()
        if not can_edit_or_delete(self.request.user, instance):
            raise ValidationError({"error": "Only the owner can modify an expense while it is in DRAFT status."})
        serializer.save()

    def perform_destroy(self, instance):
        if not can_edit_or_delete(self.request.user, instance):
            raise ValidationError({"error": "Only the owner can delete an expense while it is in DRAFT status."})
        instance.delete()

    @action(detail=True, methods=["post"], url_path="submit")
    def submit(self, request, pk=None):
        expense = self.get_object()
        try:
            expense = submit_expense(actor=request.user, expense_id=expense.id)
        except ExpenseDomainError as exc:
            return Response({"error": exc.message}, status=exc.status_code)

        return Response(self.get_serializer(expense).data, status=status.HTTP_200_OK)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsManagerOrAdmin],
        url_path="approve",
    )
    def approve(self, request, pk=None):
        expense = self.get_object()
        request_id = getattr(request, "request_id", None)
        try:
            expense = approve_expense(
                actor=request.user,
                expense_id=expense.id,
                request_id=request_id,
            )
        except ExpenseDomainError as exc:
            return Response({"error": exc.message}, status=exc.status_code)

        return Response(self.get_serializer(expense).data, status=status.HTTP_200_OK)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsManagerOrAdmin],
        url_path="reject",
    )
    def reject(self, request, pk=None):
        expense = self.get_object()
        request_id = getattr(request, "request_id", None)
        rejection_reason = request.data.get("rejection_reason", "")
        try:
            expense = reject_expense(
                actor=request.user,
                expense_id=expense.id,
                rejection_reason=rejection_reason,
                request_id=request_id,
            )
        except ExpenseDomainError as exc:
            return Response({"error": exc.message}, status=exc.status_code)

        return Response(self.get_serializer(expense).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="reimburse")
    def reimburse(self, request, pk=None):
        expense = self.get_object()
        try:
            expense = reimburse_expense(actor=request.user, expense_id=expense.id)
        except ExpenseDomainError as exc:
            return Response({"error": exc.message}, status=exc.status_code)

        return Response(self.get_serializer(expense).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=["get"], url_path="history")
    def history(self, request, pk=None):
        expense = self.get_object()
        records = expense.history.select_related("history_user").order_by("-history_date")

        data = [
            {
                "history_id": record.history_id,
                "history_date": record.history_date,
                "history_type": record.history_type,
                "changed_by": record.history_user.email if record.history_user else None,
                "status": record.status,
                "amount": str(record.amount),
                "currency": record.currency,
                "rejection_reason": record.rejection_reason,
            }
            for record in records
        ]
        return Response(data, status=status.HTTP_200_OK)

    @action(detail=False, methods=["get"], url_path="summary")
    def summary(self, request):
        queryset = self.filter_queryset(self.get_queryset())

        totals_by_currency = (
            queryset.values("currency")
            .annotate(
                total_amount=Sum("amount"),
                count=Count("id"),
            )
            .order_by("currency")
        )

        by_status = (
            queryset.values("status")
            .annotate(
                total_amount=Sum("amount"),
                count=Count("id"),
            )
            .order_by("status")
        )

        by_category = (
            queryset.values("category__name", "category__monthly_budget")
            .annotate(
                total_amount=Sum("amount"),
                count=Count("id"),
            )
            .order_by("-total_amount")
        )

        return Response(
            {
                "total_records": queryset.count(),
                "totals_by_currency": list(totals_by_currency),
                "by_status": list(by_status),
                "by_category": list(by_category),
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["get"], url_path="export-csv")
    def export_csv(self, request):
        queryset = self.filter_queryset(self.get_queryset())

        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="expenses_report.csv"'

        writer = csv.writer(response)
        writer.writerow([
            "ID",
            "Date",
            "Title",
            "Category",
            "Amount",
            "Currency",
            "Status",
            "Employee Email",
        ])

        for expense in queryset:
            writer.writerow([
                str(expense.id),
                expense.expense_date,
                expense.title,
                expense.category.name if expense.category else "",
                expense.amount,
                expense.currency,
                expense.status,
                expense.user.email,
            ])

        return response


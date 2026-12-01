from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.reports.selectors import get_expense_summary
from apps.users.models import User


class ExpenseSummaryReportView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Financial expense summary report",
        description="Aggregates total expenses by status, category, and month. Restricted to manager, finance, and admin roles.",
        responses={200: dict},
    )
    def get(self, request):
        allowed_roles = {User.Role.MANAGER, User.Role.FINANCE, User.Role.ADMIN}
        if request.user.role not in allowed_roles:
            return Response(
                {"detail": "You do not have permission to view financial reports."},
                status=403,
            )

        data = get_expense_summary()
        return Response(data)

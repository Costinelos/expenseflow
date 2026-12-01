from django.urls import path
from apps.reports.views import ExpenseSummaryReportView

app_name = "reports"

urlpatterns = [
    path("summary/", ExpenseSummaryReportView.as_view(), name="summary"),
]
